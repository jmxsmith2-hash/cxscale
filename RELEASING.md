# Releasing

## Putting CXscale in a new public repository (once)

The public repository starts from one commit, "CXscale 1.1.0" (the version in `pyproject.toml`), with none of the
private repository's history, branches or tags.

1. Make the repository, empty and public (no README, licence or `.gitignore`: CXscale has its own):

   ```bash
   gh repo create you/cxscale --public --description "Print any brick set at 1x to 10x, with parts that still snap together"
   ```

2. Point the links at it (the README's badges and clone command, and the project's URLs), and commit on the branch
   you are releasing:

   ```bash
   python scripts/set_repo.py you/cxscale
   git commit -am "Point the links at the public repository"
   ```

3. Make the one-commit branch from it and push that as the new repository's `main`, with the release tag:

   ```bash
   git checkout --orphan public-main
   git commit -m "CXscale 1.1.0"
   git remote add public https://github.com/you/cxscale.git
   git push public public-main:main
   git tag -a v1.1.0 -m "CXscale 1.1.0"
   git push public v1.1.0
   ```

   Push the tag by name: `git push --tags` would also push the old private tag `pre-cxscale-2026-11-27`.

4. Set the repository up:

   ```bash
   gh repo edit you/cxscale --add-topic ldraw --add-topic 3d-printing --add-topic bambu-lab --add-topic 3mf \
     --add-topic brick --add-topic python --enable-discussions --homepage "https://github.com/you/cxscale#readme"
   gh api -X PUT repos/you/cxscale/private-vulnerability-reporting
   ```

   Then, on GitHub, in **Settings**, **General**, **Social preview**, upload `docs/images/social-preview.png`.
   [SECURITY.md](SECURITY.md) sends reports to private vulnerability reporting, so it must be on.

5. Make the release from the tag, with the 1.1.0 notes from [CHANGELOG.md](CHANGELOG.md):

   ```bash
   python scripts/release_notes.py 1.1.0 > NOTES.md
   gh release create v1.1.0 --repo you/cxscale --title "CXscale 1.1.0" --notes-file NOTES.md --latest
   ```

   Don't commit `NOTES.md`.

6. From then on, work in the public repository: `git switch -c main public/main` (or clone it fresh).

## Every later release

1. Check: `ruff check src tests`, `mypy src`, `pytest -q`, and `pytest -m "real and smoke"` with LDraw and Blender.
2. In [CHANGELOG.md](CHANGELOG.md), rename **Unreleased** to the new version and the date, and start a new empty
   **Unreleased** above it.
3. Set the version in `pyproject.toml` and `src/cxscale/__init__.py` (they must match; `cxscale doctor` shows it).
4. Commit, tag and push:

   ```bash
   git commit -am "CXscale 1.2.0"
   git tag -a v1.2.0 -m "CXscale 1.2.0"
   git push && git push origin v1.2.0
   ```

5. Make the GitHub release from the tag: `python scripts/release_notes.py 1.2.0 > NOTES.md`, then
   `gh release create v1.2.0 --title "CXscale 1.2.0" --notes-file NOTES.md`.
6. Make the Windows installer on a Windows PC: double-click `build-installer.bat` (it needs the `.venv` from
   `setup.bat`, and the internet). Try it once (install, open CXscale, add the example), then attach it:
   `gh release upload v1.2.0 build/windows/CXscale-Setup-1.2.0.exe`. The README's Quick start links to it.

Versions follow [semantic versioning](https://semver.org): a fix is 1.1.1, something new is 1.2.0, and a change
that breaks saved sets, settings or commands is 2.0.0.
