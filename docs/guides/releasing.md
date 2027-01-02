# Releasing

How the owner publishes a release: one button, one approval. The target design is in the
[technical spec](../spec/technical/01-backbone.md) (§1.10, [§1.17](../spec/technical/08-interface-and-checks.md)) and
[D41](../spec/decisions/d001-d050.md); the one-time GitHub settings are in
[issue #7](https://github.com/Kahncode/jess/issues/7), not here.

## Release

1. Check that the commit to release, usually the last of `main`, passed CI: its `ci-ok` is green on the
   [commit list](https://github.com/Kahncode/jess/commits/main). The workflow refuses a commit whose CI didn't pass, or
   is still running.
2. Open [Actions, Release](https://github.com/Kahncode/jess/actions/workflows/release.yaml), choose **Run workflow**,
   keep the branch `main`, and run it:
   - **Commit** empty: the last commit of `main`. Fill in the SHA of an earlier one to release only up to it. It must be
     on `main` and come after every version already tagged, pre-releases included: a release never goes back. A release
     candidate's own commit can become the stable release.
   - **Version** empty: the next version is computed from the commits since the last release (below). Fill it in only to
     choose another, such as `1.0.0`.
   - **Pre-release** ticked: a release candidate, `-rc.N` of the next version. It doesn't move the image's `latest` tag.
3. When the run waits, open it. Its **plan** job's summary shows the version, the commit and the release notes. If they
   are right, choose **Review deployments**, tick `release` and approve. Reject, or cancel the run, otherwise: nothing
   has been published yet.
4. The **publish** job builds and pushes the three images, the brain's and the sandbox's then Jess's, signs them, and
   last creates the tag and the release. Check the version in [Releases](https://github.com/Kahncode/jess/releases): its
   notes end with the images' digests.

The first release with a new image creates its package on GitHub, private at first. Servers pull without an account, so
make it public before they update:
[jess-brain's settings](https://github.com/users/Kahncode/packages/container/jess-brain/settings) and
[jess-sandbox's](https://github.com/users/Kahncode/packages/container/jess-sandbox/settings), **Change visibility**,
**Public**.

A run that fails before the tag is made left no tag and no release: fix the cause and run it again. An image it pushed
under the same version tag is replaced, but a server may already have installed it: then give the next run a higher
**Version**.

If **Hold the commit** fails, the workflow files of the commit differ from `main`'s: they changed after you started the
run, or since the earlier commit you gave. Nothing was published. Release the last commit of `main` instead, or push a
branch at the commit yourself (`git push origin <sha>:refs/heads/hold-release`), run the workflow again with that
**Commit**, and delete the branch afterwards.

## The version

Computed by [scripts/release.py](../../scripts/release.py), from the
[Conventional Commits](https://www.conventionalcommits.org) since the last release, the highest stable `v*` tag:

| Since the last release | Before 1.0 | From 1.0 |
| --- | --- | --- |
| a breaking change (`feat!:`, or a `BREAKING CHANGE:` footer) | `0.4.2` → `0.5.0` | `1.4.2` → `2.0.0` |
| a `feat` | `0.4.2` → `0.5.0` | `1.4.2` → `1.5.0` |
| anything else | `0.4.2` → `0.4.3` | `1.4.2` → `1.4.3` |

The first release is `0.1.0`. A version given by hand must be [SemVer](https://semver.org) without build metadata
(`1.2.0`, `1.2.0-rc.1`), higher than every version already tagged; a pre-release must have a pre-release part. With no
commit since the last release, there is nothing to release.

The notes list the commits in sections: breaking changes, features, fixes, other changes. To preview them on your
machine:

```sh
uv run --no-project scripts/release.py          # the next version and its notes
uv run --no-project scripts/release.py --prerelease --version 1.0.0-rc.1
uv run --no-project scripts/release.py --commit <sha>
```

## What a release publishes

| What | Where |
| --- | --- |
| The tag `vX.Y.Z` on the commit, and the GitHub release with the notes | [Releases](https://github.com/Kahncode/jess/releases) |
| One image for `linux/amd64` and `linux/arm64`, under one digest | `ghcr.io/kahncode/jess` |
| The image of the `brain` container, for the same platforms. Jess's image names it by digest in its Compose file (the build argument `BRAIN_IMAGE`) | `ghcr.io/kahncode/jess-brain` |
| The image of the `sandbox` container, named the same way (`SANDBOX_IMAGE`) | `ghcr.io/kahncode/jess-sandbox` |
| Their tags: the version (`X.Y.Z`), the full commit, and `latest` unless it is a pre-release | all three |
| The version and commit, as labels (`org.opencontainers.image.version`, `.revision`) and, for Jess's, in `GET /health` | in each image |
| The release notes, which the updater shows on the update card and in the history (the build context `release-notes`) | in Jess's image, `/app/release-notes.md` |
| A keyless cosign signature of each image and of each platform's image | next to the image, and in Sigstore's transparency log |

## Who does what

| Step | Identity | Permissions |
| --- | --- | --- |
| Check the branch and CI, plan the version | the workflow's `GITHUB_TOKEN` | `contents: read`, `actions: read` |
| Approve | the owner, the required reviewer of the `release` environment | |
| Build, push and sign the images | the workflow's `GITHUB_TOKEN`, and its OIDC identity for the signature | `packages: write`, `id-token: write` |
| Create the tag and the release | the workflow's `GITHUB_TOKEN`, in the approved run | `contents: write` |

GitHub never lets a `GITHUB_TOKEN` tag a commit whose files under `.github/workflows/` differ from `main`'s, unless a
branch or tag already points at that commit ([GitHub's
rule](https://github.blog/changelog/2023-11-02-github-actions-enforcing-workflow-scope-when-creating-a-release)). So the
**publish** job first points a branch, `release/vX.Y.Z`, at the commit it releases, and deletes it at the end.

The **publish** job has `contents: write` for that branch and for its last step, and runs only once the owner approved
it in the `release` environment. It checks out with `persist-credentials: false`, so the build never sees a token that
can write to the repository.

The tag is created with the workflow's own `GITHUB_TOKEN`, with no app, key or secret to keep
([D60](../spec/decisions/d051-d100.md)). It is bookkeeping: servers never trust a git tag. The updater reads the image's
tags from the registry and installs only an image signed by this workflow on `main` (below). The `v*` tag ruleset,
`version tags`, restricts updates and deletions, not creations, and has no bypass list: on a repository owned by a
personal account, a ruleset can't let the GitHub Actions identity bypass a restriction on creations.

## The signature

The three images are signed with [cosign](https://docs.sigstore.dev/cosign/signing/overview/), keyless: the certificate
is issued to the workflow's GitHub identity for that run only.

- The host tools, for the installer and the updater, accept an image only when cosign verifies a signature of its digest
  by `https://github.com/Kahncode/jess/.github/workflows/release.yaml@refs/heads/main`, issued by GitHub Actions for a
  `workflow_dispatch` run of this repository (`jess_host.image_signature.verify_image`).
- Anything else, including a failure to check, refuses the image. They need cosign 3 on the server.

To check a release by hand, with its digest from the release notes:

```sh
cosign verify ghcr.io/kahncode/jess@sha256:<digest> \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  --certificate-identity https://github.com/Kahncode/jess/.github/workflows/release.yaml@refs/heads/main
```

A run started from another branch would sign with that branch's name, so its image would be refused even if it were
approved.
