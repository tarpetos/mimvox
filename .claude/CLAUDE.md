# Notes for coding agents

Follow [CONTRIBUTING.md](../CONTRIBUTING.md), in particular:

- **Comments:** only when fully justified (a workaround, an outside constraint, a measured number), one or two lines.
  Never restate the code, never write module essays or history. When in doubt, leave it out.
- **American English only**, never British ("license", "color", "canceled"), in everything: documentation, website, app
  texts, code, comments, commits, pull requests. See "Ground rules".
- Commit and pull request titles: Conventional Commits, see "Commit messages".
- Update a branch only by rebasing it onto `origin/master`; never merge `master` into a branch (see "Branch names").
- No attribution lines in commits or pull requests (no "Generated with", no co-author or session trailers).
- Before a release, and in every change that touches models, Commercial mode, the mark, prices or what the app sends:
  go through "License matters at each release". It is about money and a contract; ask the seller when in doubt.
- Every release brings the docs of the website (`site/docs`) up to date and sets `CHECKED_AGAINST` in
  `site/docs/docs.js` to the new version: see the list after "A release is one command" in "Checks".
- Before pushing, run the commands in "Checks"; CI runs the same on Linux, Windows and macOS.
- New non-ML code is Rust. Python stays for the engine's ML work and the code already there.
