# Contributing

Bug reports, ideas and pull requests are welcome. Open an issue first for anything larger than a small fix, so the
change can be discussed before you spend time on it.

## Terms for contributions

The project is licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE.md), and its author keeps the right to
offer it under other terms, including commercial ones. To keep that possible, every contribution is accepted on these
terms:

- You confirm that you wrote the contribution yourself, or otherwise have the right to submit it under these terms.
- You grant the project's author (tarpetos) a perpetual, worldwide, non-exclusive, royalty-free, irrevocable license
  to use, copy, modify, publish, distribute, sublicense and relicense your contribution, under any terms, including
  commercial ones.
- Your contribution is published in this repository under the project's license.

Opening a pull request means you agree to these terms.

## Ground rules

- Code, comments, documentation and commit messages in English. The app shows its texts in 15 languages: the app's
  are in `crates/desktop/locales/<code>.json`, the engine's in `engine/src/mimvox_engine/locales/<code>.json`. A new
  text goes into every language's file; tests fail when one is missing.
- The app is event-driven: no polling loops, no `while True` with sleeps or timeouts. Background threads post events
  to the UI; the engine runs on one asyncio loop (see [docs/architecture.md](docs/architecture.md)).
- The engine protocol in [contract/engine-protocol.md](contract/engine-protocol.md) is the source of truth: change it
  together with the app and the engine.
- A change that makes setup install something new the app or engine depends on (a Python package, a model, the Applio
  commit) also bumps `tools/setup/runtime_version.txt`: installed apps that update to it then ask the user to run setup
  again.
- The app must stay usable for its purpose only: cloning your own voice, or a voice you have explicit permission for
  (see [DISCLAIMER.md](DISCLAIMER.md)).

## Checks

Pull requests run one workflow, `.github/workflows/ci.yml`: the title check, the linters (`.github/workflows/lint.yml`), the tests (`.github/workflows/test.yml`) and **Paths** (below). Editing the title or text runs every check again. Run the linters and tests locally before pushing:

```
uvx ruff@0.17.5 format --check . && uvx ruff@0.17.5 check .
cargo fmt --all --check && cargo clippy --workspace --all-targets -- -D warnings && cargo test --workspace
uv run --group test pytest
```

`uvx ruff@0.17.5 format .`, `uvx ruff@0.17.5 check --fix .` and `cargo fmt` fix most findings; code is formatted by them, never by hand. Python uses `pathlib` for paths. Ruff's rules are in `pyproject.toml`, rustfmt's in
`rustfmt.toml`.

Every release pull request (branch `chore/release-x.y.z`), and every pull request that changes setup (`tools/setup/`,
`crates/engine-client/`, `setuprun.rs`, the uv the installers carry), also runs **Fresh setup**
(`.github/workflows/fresh-setup.yml`): `tools/setup/setup.py` on an empty data folder on Windows, Linux and macOS,
with the uv the app ships and, on Windows, by the `\\?\` path the installed app uses, without models, then a check of
each environment against `tools/setup/locks`. Its checks show on the release pull request. Merge a release pull request
only after Fresh setup is green on its last commit; to run it again, push an empty commit
(`git commit --allow-empty -m "chore(release): run fresh setup again"`). On another branch, start it by hand with
`gh workflow run fresh-setup.yml --ref <branch>` once the workflow is on `master`.

Every pull request also runs **Paths** on Linux, macOS, Windows Server 2022 and Windows Server 2025, the last two
once as the image is and once with long paths turned off. `tools/paths/oracle.py` creates files with hostile names
(`aux.wav`, `Voice.`, a control character, a name too long) in a new temporary folder, through the calls that take a
name as it is written. It then asks the system what a program gets under each name, each path (`..`, links, another
case, a short name, a path past 260 characters) and each other shape of a text (relative, `C:name`, `\\?\`, a share),
and checks its claims about that; it asks Python 3.10 to 3.14 and Rust's standard library (`crates/path-view`) the same
and checks that they get what the system gives. Every claim must have checked a least number of cases, and a job fails
when the Rust side cannot be asked. The script calls `os` directly, because `pathlib` rewrites the paths it is asked
about; what `pathlib` and `os.path` make of each text is measured and recorded.

What each system did is kept in `tools/paths/recorded/<system>.json`, named by the system, its file system, whether
case tells names apart and, on Windows, whether long paths are on. A job fails when its system does something else
than its record, and also when there is no record for it (exit code 3, "nothing is recorded"), which is what a new
image, a new Windows build or a new Python looks like; the job names its images by version (`ubuntu-26.04`,
`macos-26`) so that this happens in a pull request that changes them. To refresh a record, take the file from the
job's log (the groups "The record ...") or from its `paths-<image>` artifact, read what changed against the old file,
and commit it to `tools/paths/recorded` in a pull request that says what the system now does differently.

The script needs Python 3.10 or newer and nothing else, removes what it made (also when it is stopped), reports a
folder an earlier killed run left, and writes all it saw to one file, so it runs on any computer:
`python tools/paths/oracle.py --out result.json --recorded tools/paths/recorded`.

A pull request that adds lines under `## Unreleased` in `CHANGELOG.md` adds the same lines, translated, under
`## Unreleased` in each `docs/changelog/CHANGELOG_<XX>.md` (the suffixes of `docs/readme`), where the app reads its
notes in the app's language; a test checks that every file has as many entries there.

A release is one command from `origin/master`: `cargo xtask release X.Y.Z`. It makes the branch
`chore/release-X.Y.Z`, sets the version in every crate and `Packager.toml`, turns `## Unreleased` into `## X.Y.Z` in
all changelogs, renders `docs/screenshots` and `docs/demo.gif` again when the app's screens changed since the last
version (`--shots` or `--no-shots` to decide), and opens the pull request. Merge it when every check is green, then
tag the merge commit `vX.Y.Z` and push the tag: that builds the installers and publishes the release.
`cargo xtask shots` renders the screenshots alone.

## Comments

Code explains itself through names, types and structure. A comment is the exception, written only when it is
fully justified: when a reader would otherwise get something wrong and the code cannot say it.

- **Write one** for a reason the code cannot show: a workaround for a bug or a platform quirk, a constraint from
  outside (the protocol, a thread, `unsafe`, a file format), or where a number comes from when it was measured or
  tuned (one line, with the number).
- **Do not write one** that repeats what the code or a name already says, describes a field or a function whose
  signature is clear, narrates history ("used to", "now", "since 0.3"), or explains the feature to a user.
  Architecture and behaviour belong in `docs/` and `contract/`, not in module headers.
- Keep it short: one or two lines. No essays, no lists of measurements, no cross-references to other files unless the
  link is the point.
- Doc comments (`///`, `//!`, Python docstrings) only on items whose contract is not obvious from the signature.
- When in doubt, leave it out.

## Commit messages

Pull requests are squash-merged: the pull request's title becomes the one commit on `master` (the pull request number
is added to it), and its description becomes the commit body. A check (`PR title`) refuses a title that does not
follow this convention ([Conventional Commits](https://www.conventionalcommits.org/)):

```
type(scope): summary
```

- **type**, one of:
  - `feat`: something new the user can do;
  - `fix`: something that did not work and now does;
  - `perf`: the same, faster or lighter;
  - `refactor`: code changed, behaviour not;
  - `docs`: documentation only;
  - `build`: installers, build scripts, dependencies;
  - `ci`: GitHub workflows;
  - `chore`: the rest (version bumps, housekeeping);
  - `revert`: undoes an earlier commit.
- **scope**, optional, one of:
  - `app`: the Rust desktop app;
  - `desktop`: what the system shows for the app outside its window (menu entry, macOS bundle texts);
  - `engine`: the Python engine;
  - `api`: the HTTP API (`crates/api`, `mimvox-server`);
  - `mcp`: the MCP server (`crates/mcp`);
  - `setup`: `setup.sh` / `setup.cmd` and `tools/setup`;
  - `site`: the project page (`site/`, `.github/workflows/pages.yml`);
  - `build`, `ci`, `docs`, `release`, `deps`.
- **summary**: what changes, as seen by a user where there is one. It has no full stop at the end. Keep it short;
  details belong in the description.
- **Breaking change**: `!` before the colon (`feat(engine)!: ...`), with the details in the description.

Examples:

```
feat(app): update the app from inside it on every platform
fix(setup): find setup.sh in AppImage, .deb and macOS installs
docs: explain the Book mode's chapter controls
chore(release): 0.1.6
```

Direct commits to `master` (maintainers only) follow the same convention.

## Branch names

`type/what`, with the commit types above and a few lowercase words joined by `-`: `feat/setup-locks`,
`fix/llama-unpack-rmtree`, `ci/fresh-setup`, `chore/release-0.9.2`. No tool prefix and no random suffix: a branch
made with one (`claude/name-0c5889`) is renamed before its pull request is opened.

Bring a branch up to date with `git rebase origin/master`, never by merging `master` into it. A check
(`No merge commits`) refuses a pull request that has a merge commit.
