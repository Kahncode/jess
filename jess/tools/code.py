"""
The tools that run code (tech §4.1), in the sandbox, on the task's files: Python, a shell, git, and a download.

None reaches a network but the services named in the call, each one you allowed (D167).
"""

import json
import shlex
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from jess.commands.decisions.raising import RaiseApproval
from jess.commands.proposals.workspaces import propose_host
from jess.commands.workspaces.hosts import CodeKey, allowed_hosts, code_keys
from jess.outside.sources import Whose, declare
from jess.sandbox.files import inside
from jess.tools.asking import Asked, NoArguments, asked
from jess.tools.registry import NOT_SUB_RUNS, Call, Result, tool
from jess.tools.sandboxed import ASKS_FOR_ROOM, Job, Ran, run_job
from shared.secrets_contract import Host

_LANGUAGES = {"python": ("python3", "-c"), "shell": ("bash", "-c")}
_DOWNLOAD = """
import os, shutil, sys, urllib.error, urllib.request
address, path = sys.argv[1:]
try:
    with urllib.request.urlopen(urllib.request.Request(address, headers={"User-Agent": "Jess"}), timeout=60) as answer:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "wb") as file:
            shutil.copyfileobj(answer, file)
        print(answer.headers.get_content_type(), os.path.getsize(path), "bytes")
except urllib.error.HTTPError as error:
    sys.exit(f"{error.code} {error.reason}")
except OSError as error:
    sys.exit(str(error))
"""
_REACHES = (
    " It reaches no network, but the hosts named in `hosts`, over HTTPS, which the user must have allowed (code_hosts"
    " lists them). With `key_id`, the variable JESS_KEY stands for that key: put it in a header or an address, where it"
    " is replaced on the way. It works at the key's own hosts alone, and never shows the key."
)


def _a_path(name: str) -> str:
    if not inside(name) or name.endswith("/"):
        msg = "a path inside the task's folder, such as data/rates.csv"
        raise ValueError(msg)
    return name


def _an_address(address: str) -> str:
    found = urlsplit(address)
    if found.scheme != "https" or not found.hostname or "@" in found.netloc or not address.isprintable():
        msg = "an address that starts with https://, with no name or password in it"
        raise ValueError(msg)
    return address


Path = Annotated[str, StringConstraints(min_length=1, max_length=500), AfterValidator(_a_path)]
Address = Annotated[str, StringConstraints(max_length=2000), AfterValidator(_an_address)]


class Reaching(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hosts: Annotated[list[Host], Field(max_length=20)] = []
    key_id: UUID | None = None
    # How long it may take
    seconds: Annotated[int, Field(ge=1, le=1800)] = 120


class CodeWanted(Reaching):
    language: Literal["python", "shell"]
    code: Annotated[str, StringConstraints(min_length=1, max_length=30_000)]


class GitWanted(Reaching):
    # Without "git" itself: ["clone", "https://example.com/tool.git"]
    arguments: Annotated[list[Annotated[str, StringConstraints(max_length=2000)]], Field(min_length=1, max_length=50)]


class DownloadWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    address: Address
    path: Path


class HostWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    host: Host


class Reachable(BaseModel):
    hosts: list[str]
    keys: list[CodeKey]


declare(Reachable, Whose.YOURS)
declare(CodeKey, Whose.YOURS)


@tool(
    "code_run",
    "Run Python or a shell command on the task's files, for whatever code does better than you: a sum, a conversion, a"
    " sort, a check. It starts in their folder, and the files it leaves there are kept for the next time. Print what"
    " you need to read. Give a file the user added with files_add first." + _REACHES,
    CodeWanted,
    answers=Ran,
    commands=ASKS_FOR_ROOM,
)
async def run_code(call: Call, wanted: CodeWanted) -> Result:
    command = (*_LANGUAGES[wanted.language], wanted.code)
    return await run_job(call, Job(command, wanted.hosts, wanted.key_id, wanted.seconds))


@tool(
    "code_git",
    "Run git on the task's files. A clone is shallow unless you give --depth." + _REACHES,
    GitWanted,
    answers=Ran,
    commands=ASKS_FOR_ROOM,
)
async def run_git(call: Call, wanted: GitWanted) -> Result:
    return await run_job(call, Job(("git", *_shallow(wanted.arguments)), wanted.hosts, wanted.key_id, wanted.seconds))


def _shallow(arguments: list[str]) -> list[str]:
    if arguments[0] != "clone" or any(each.startswith("--depth") for each in arguments):
        return arguments
    return ["clone", "--depth=1", *arguments[1:]]


@tool(
    "web_download",
    "Download one file into the task's files, from a host the user allowed code to reach.",
    DownloadWanted,
    answers=Ran,
    given_to=NOT_SUB_RUNS,
    commands=ASKS_FOR_ROOM,
)
async def download(call: Call, wanted: DownloadWanted) -> Result:
    # Validated as an address with a host; its port when it isn't HTTPS's own
    host = urlsplit(wanted.address).netloc.lower().removesuffix(":443")
    hosts = [HostWanted(host=host).host]
    return await run_job(call, Job(("python3", "-c", _DOWNLOAD, wanted.address, wanted.path), hosts))


@tool(
    "code_hosts",
    "List the hosts the user lets code reach, and the keys it may use there.",
    NoArguments,
    answers=Reachable,
    given_to=NOT_SUB_RUNS,
)
async def hosts(call: Call, _: NoArguments) -> Result:
    async with call.transaction() as session:
        content = Reachable(
            hosts=sorted(await allowed_hosts(session)), keys=[key for key, _ in await code_keys(session)]
        )
    return Result(f"Read {len(content.hosts)} hosts", content)


@tool(
    "code_propose_host",
    "Ask the user, with a card, to let code reach a host, such as api.example.com. It is asked once, for all code."
    " Nothing changes until they tap yes.",
    HostWanted,
    given_to=NOT_SUB_RUNS,
    answers=Asked,
    commands=(RaiseApproval,),
)
async def propose(call: Call, wanted: HostWanted) -> Result:
    async with call.transaction() as session:
        return asked(await propose_host(session, wanted.host))


def code_of(name: str, arguments: dict[str, object]) -> str | None:
    """What a call ran, for Show work. None: it ran nothing you would read."""
    if name == "code_run":
        return str(arguments.get("code", ""))
    if name == "scripts_run":
        return f"{arguments.get('name')}({json.dumps(arguments.get('given', {}), ensure_ascii=False)})"
    if name == "scripts_write" and isinstance(files := arguments.get("files"), list):
        return "\n\n".join(
            f"# {each.get('path')}\n{each.get('text') or ''}" for each in files if isinstance(each, dict)
        )
    given = arguments.get("arguments")
    return shlex.join(["git", *map(str, given)]) if name == "code_git" and isinstance(given, list) else None
