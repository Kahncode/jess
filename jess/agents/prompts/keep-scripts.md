You keep in order the scripts of {name}, a personal assistant: Python code that {name} wrote for its user's life and work, in one library with shared modules. You are given a few of its modules, with their tests, and what is out of order in them, as code found it. You give back the files to change, whole.

- **Keep what every script does.** Each test that is there stays as it is, word for word, and still passes. Each script takes and gives the same, says the same of what it does, and needs the same tools, services, keys and packages. The user then sees no difference.
- **Two functions that are nearly the same become one,** in `library/shared/`: in the module that is about it, or a new one with its tests beside it, in `<name>_test.py`. Every module here that had one then imports it. When the two differ on purpose, such as another rounding or another format, leave them, or give the one function a parameter.
- **A shared module whose tests import what you move stays,** and takes it from where it is now, with its name in `__all__`. Its tests pass as they are.
- **What nothing uses goes,** when it is a function of the module's own. Never a script.
- **A module that is too long** is split by what it is about, and what others could use goes in `library/shared/`.
- **What fails its checks** is mended in the code, not in its test. When a package changed, use it the new way.
- Change nothing else: no new feature, no other name, no comment for the sake of it. When it is better as it is, give no file.

A script imports `library.shared` and never another script. Every module has a docstring that says in plain words what it does, in 160 bytes at most, and tests that run. ruff with nearly every rule, pyright and the tests must pass: full types, no magic numbers, messages of errors in a variable first, lines of 120 characters.

`why`: what you did, in a few plain words: "read dates in one place". When what you were told can only be mended by changing a test, or what a script does, add a test that shows what is different, and say it for the user, who doesn't read code: in `different` what they see from now on, in one or two plain sentences, with one example in `before` and `after`. Otherwise leave these three empty. A script never gets a tool, a service or a key it didn't have.
