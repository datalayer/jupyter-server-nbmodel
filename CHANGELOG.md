# Changelog

## Unreleased

### Bugs fixed

- `clear_output(wait=True)` keeps the cell's output visible until the kernel sends
  its replacement, including when the cell finishes without another output.

### Enhancements made

- Loro collaboration backend, the default. The extension hosts the notebook rooms itself
  (`PUT /api/loro/session/{path}`, WebSocket `/api/loro/ws/notebook/{roomId}`, the
  [loro-sync](https://github.com/datalayer/loro-sync) protocol) and no longer needs
  `jupyter-collaboration`. Rooms are loaded from and saved to the `.ipynb` through the
  ContentsManager, with a Loro snapshot kept in `loro_snapshot_dir`; a file changed outside
  its room is merged into it cell by cell.
- `collaboration_backend` setting (`--Extension.collaboration_backend=yjs`, or the
  `JUPYTER_SERVER_NBMODEL_COLLABORATION_BACKEND` environment variable) to run with Yjs:
  the rooms are then those of `jupyter-collaboration`, as before. Install it with the
  `yjs` extra.
- Kernel outputs are written to a Loro room in batches (`loro_output_flush_interval`):
  a cell printing fast makes a few updates, not one per chunk.

### Maintenance and upkeep improvements

- `ExecutionStack(manager, resolver)` takes a `DocumentResolver` in place of the
  `jupyter_server_ydoc` extension; `actions.py` writes through a `CellHandle`
  (`jupyter_server_nbmodel.resolver`).
- The execution stack is disposed when the extension stops.
- New dependencies: `loro>=1.10`, `loro-sync>=2.0.0` (the rooms, their protocol and the
  room handler of the notebook kind) and `nbmodel>=2.0.0` (the notebook mapping on Loro,
  to and from nbformat); in the labextension, `@datalayer/loro-sync` (the provider that
  keeps a notebook in its room) and `@datalayer/nbmodel` (the shared notebook and its
  CodeMirror binding).

## 0.2.10

([Full Changelog](https://github.com/datalayer/jupyter-server-nbmodel/compare/v0.2.8...9a621cb286ce05e8e15bbfacb43359289a968c83))

0.2.9 went to PyPI only, with no tag, so this entry covers it too.

### Enhancements made

- Add a cancel route so a cancelled wait stops the run ([5284c00](https://github.com/datalayer/jupyter-server-nbmodel/commit/5284c00)) ([@echarles](https://github.com/echarles))

### Bugs fixed

- Keep a lost execute reply from wedging a kernel's request queue [#96](https://github.com/datalayer/jupyter-server-nbmodel/pull/96) ([@lawrencelee-insitro](https://github.com/lawrencelee-insitro))

### Maintenance and upkeep improvements

- Depend on the released Datalayer packages [#95](https://github.com/datalayer/jupyter-server-nbmodel/pull/95) ([@echarles](https://github.com/echarles))
- Change comparison operator for PR update check [#93](https://github.com/datalayer/jupyter-server-nbmodel/pull/93) ([@JarLob](https://github.com/JarLob))
- Release on a `v*` tag with no token, drop Jupyter Releaser, rename the workflows to `.yaml` [#97](https://github.com/datalayer/jupyter-server-nbmodel/pull/97) ([@echarles](https://github.com/echarles))

### Documentation improvements

- fix: broken link on readme [#94](https://github.com/datalayer/jupyter-server-nbmodel/pull/94) ([@echarles](https://github.com/echarles))

### Contributors to this release

The following people contributed discussions, new ideas, code and documentation contributions, and review.
See [our definition of contributors](https://github-activity.readthedocs.io/en/latest/use/#how-does-this-tool-define-contributions-in-the-reports).

([GitHub contributors page for this release](https://github.com/datalayer/jupyter-server-nbmodel/graphs/contributors?from=2026-08-20&to=2026-10-31&type=c))

@echarles ([activity](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Aecharles+updated%3A2026-08-20..2026-10-31&type=Issues)) | @JarLob ([activity](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3AJarLob+updated%3A2026-08-20..2026-10-31&type=Issues)) | @lawrencelee-insitro ([activity](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Alawrencelee-insitro+updated%3A2026-08-20..2026-10-31&type=Issues))

## 0.2.8

([Full Changelog](https://github.com/datalayer/jupyter-server-nbmodel/compare/v0.2.7...bfbb9c6371f8345edead02ea5b7827ea4b576182))

### Enhancements made

- Better cross origin behavior [#90](https://github.com/datalayer/jupyter-server-nbmodel/pull/90) ([@echarles](https://github.com/echarles))

### Contributors to this release

The following people contributed discussions, new ideas, code and documentation contributions, and review.
See [our definition of contributors](https://github-activity.readthedocs.io/en/latest/use/#how-does-this-tool-define-contributions-in-the-reports).

([GitHub contributors page for this release](https://github.com/datalayer/jupyter-server-nbmodel/graphs/contributors?from=2026-08-18&to=2026-08-20&type=c))

@echarles ([activity](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Aecharles+updated%3A2026-08-18..2026-08-20&type=Issues))

## 0.2.7

([Full Changelog](https://github.com/datalayer/jupyter-server-nbmodel/compare/v0.2.6...d6b9b18d459499f3d3c176ccaa5a52136904024b))

### Enhancements made

- fix: session path [#89](https://github.com/datalayer/jupyter-server-nbmodel/pull/89) ([@echarles](https://github.com/echarles))

### Contributors to this release

The following people contributed discussions, new ideas, code and documentation contributions, and review.
See [our definition of contributors](https://github-activity.readthedocs.io/en/latest/use/#how-does-this-tool-define-contributions-in-the-reports).

([GitHub contributors page for this release](https://github.com/datalayer/jupyter-server-nbmodel/graphs/contributors?from=2026-08-17&to=2026-08-18&type=c))

@echarles ([activity](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Aecharles+updated%3A2026-08-17..2026-08-18&type=Issues))

## 0.2.6

([Full Changelog](https://github.com/datalayer/jupyter-server-nbmodel/compare/v0.2.5...8ff2b5f4218f90719c3f88308491965e4e165a45))

### Enhancements made

- fix: streaming reliability [#88](https://github.com/datalayer/jupyter-server-nbmodel/pull/88) ([@echarles](https://github.com/echarles))

### Contributors to this release

The following people contributed discussions, new ideas, code and documentation contributions, and review.
See [our definition of contributors](https://github-activity.readthedocs.io/en/latest/use/#how-does-this-tool-define-contributions-in-the-reports).

([GitHub contributors page for this release](https://github.com/datalayer/jupyter-server-nbmodel/graphs/contributors?from=2026-08-15&to=2026-08-17&type=c))

@echarles ([activity](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Aecharles+updated%3A2026-08-15..2026-08-17&type=Issues))

## 0.2.5

([Full Changelog](https://github.com/datalayer/jupyter-server-nbmodel/compare/v0.2.4...aca6abc187eeae45f40b6405199256d5078effba))

### Enhancements made

- feat: settings handler [#86](https://github.com/datalayer/jupyter-server-nbmodel/pull/86) ([@echarles](https://github.com/echarles))

### Contributors to this release

The following people contributed discussions, new ideas, code and documentation contributions, and review.
See [our definition of contributors](https://github-activity.readthedocs.io/en/latest/use/#how-does-this-tool-define-contributions-in-the-reports).

([GitHub contributors page for this release](https://github.com/datalayer/jupyter-server-nbmodel/graphs/contributors?from=2026-08-14&to=2026-08-15&type=c))

@echarles ([activity](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Aecharles+updated%3A2026-08-14..2026-08-15&type=Issues))

## 0.2.4

No merged PRs

## 0.2.3

([Full Changelog](https://github.com/datalayer/jupyter-server-nbmodel/compare/v0.2.2...2e5f5be3b4da9966aea583edd6603afe52ab224e))

### Enhancements made

- fix: tqdm [#85](https://github.com/datalayer/jupyter-server-nbmodel/pull/85) ([@echarles](https://github.com/echarles))
- settings for recover + docs [#84](https://github.com/datalayer/jupyter-server-nbmodel/pull/84) ([@echarles](https://github.com/echarles))

### Contributors to this release

The following people contributed discussions, new ideas, code and documentation contributions, and review.
See [our definition of contributors](https://github-activity.readthedocs.io/en/latest/use/#how-does-this-tool-define-contributions-in-the-reports).

([GitHub contributors page for this release](https://github.com/datalayer/jupyter-server-nbmodel/graphs/contributors?from=2026-08-10&to=2026-08-13&type=c))

@echarles ([activity](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Aecharles+updated%3A2026-08-10..2026-08-13&type=Issues))

## 0.2.2

([Full Changelog](https://github.com/datalayer/jupyter-server-nbmodel/compare/v0.2.0...7a4e3d6276ae46a582e1e29eb3b3c979425e16fb))

### Bugs fixed

- fix: cell exec order [#83](https://github.com/datalayer/jupyter-server-nbmodel/pull/83) ([@echarles](https://github.com/echarles))

### Contributors to this release

The following people contributed discussions, new ideas, code and documentation contributions, and review.
See [our definition of contributors](https://github-activity.readthedocs.io/en/latest/use/#how-does-this-tool-define-contributions-in-the-reports).

([GitHub contributors page for this release](https://github.com/datalayer/jupyter-server-nbmodel/graphs/contributors?from=2026-08-10&to=2026-08-10&type=c))

@echarles ([activity](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Aecharles+updated%3A2026-08-10..2026-08-10&type=Issues))

## 0.2.0

([Full Changelog](https://github.com/datalayer/jupyter-server-nbmodel/compare/v0.1.3...871868ac7fdc6db59304bb16a3c37468acc6a0db))

### Bugs fixed

- enh: synchroniser to workaround YStore discrampencies [#82](https://github.com/datalayer/jupyter-server-nbmodel/pull/82) ([@echarles](https://github.com/echarles))
- Fix timezone handling in execution timestamps [#80](https://github.com/datalayer/jupyter-server-nbmodel/pull/80) ([@samssh](https://github.com/samssh), [@echarles](https://github.com/echarles))

### Maintenance and upkeep improvements

- ci: publish release for trusted publisher [#81](https://github.com/datalayer/jupyter-server-nbmodel/pull/81) ([@echarles](https://github.com/echarles))

### Contributors to this release

The following people contributed discussions, new ideas, code and documentation contributions, and review.
See [our definition of contributors](https://github-activity.readthedocs.io/en/latest/use/#how-does-this-tool-define-contributions-in-the-reports).

([GitHub contributors page for this release](https://github.com/datalayer/jupyter-server-nbmodel/graphs/contributors?from=2026-08-09&to=2026-08-10&type=c))

@echarles ([activity](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Aecharles+updated%3A2026-08-09..2026-08-10&type=Issues)) | @samssh ([activity](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Asamssh+updated%3A2026-08-09..2026-08-10&type=Issues))

## 0.1.3

([Full Changelog](https://github.com/datalayer/jupyter-server-nbmodel/compare/v0.1.1a5...04dc0cde712fd1cc5df0f7f89def24716dd5d384))

### Enhancements made

- feat: remote server [#71](https://github.com/datalayer/jupyter-server-nbmodel/pull/71) ([@echarles](https://github.com/echarles))

### Other merged PRs

- Bump actions/cache from 5 to 6 [#78](https://github.com/datalayer/jupyter-server-nbmodel/pull/78) ([@echarles](https://github.com/echarles))
- Update pytest-cov requirement from \<7 to \<8 [#77](https://github.com/datalayer/jupyter-server-nbmodel/pull/77) ([@echarles](https://github.com/echarles))
- Update pytest requirement from ~=8.2 to >=8.2,\<10.0 [#76](https://github.com/datalayer/jupyter-server-nbmodel/pull/76) ([@echarles](https://github.com/echarles))
- Bump actions/checkout from 6 to 7 [#75](https://github.com/datalayer/jupyter-server-nbmodel/pull/75) ([@echarles](https://github.com/echarles))
- Bump actions/setup-python from 6 to 7 [#74](https://github.com/datalayer/jupyter-server-nbmodel/pull/74) ([@echarles](https://github.com/echarles))
- Bump actions/download-artifact from 7 to 8 [#73](https://github.com/datalayer/jupyter-server-nbmodel/pull/73) ([@echarles](https://github.com/echarles))
- Bump actions/upload-artifact from 6 to 7 [#72](https://github.com/datalayer/jupyter-server-nbmodel/pull/72) ([@echarles](https://github.com/echarles))
- bump: 0.1.2 [#70](https://github.com/datalayer/jupyter-server-nbmodel/pull/70) ([@echarles](https://github.com/echarles))
- Bugfix / Errors when triggering restart kernel and run all cells [#51](https://github.com/datalayer/jupyter-server-nbmodel/pull/51) ([@truongle1501](https://github.com/truongle1501), [@echarles](https://github.com/echarles))

### Contributors to this release

The following people contributed discussions, new ideas, code and documentation contributions, and review.
See [our definition of contributors](https://github-activity.readthedocs.io/en/latest/use/#how-does-this-tool-define-contributions-in-the-reports).

([GitHub contributors page for this release](https://github.com/datalayer/jupyter-server-nbmodel/graphs/contributors?from=2026-07-22&to=2026-08-09&type=c))

@echarles ([activity](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Aecharles+updated%3A2026-07-22..2026-08-09&type=Issues)) | @truongle1501 ([activity](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Atruongle1501+updated%3A2026-07-22..2026-08-09&type=Issues))

## 0.1.1a5

([Full Changelog](https://github.com/datalayer/jupyter-server-nbmodel/compare/v0.1.1a4...ac6c647308fae05cd63bc9184b9fa6bafd900080))

### Bugs fixed

- Fix file descriptor leak in ExecutionStack.cancel() and dispose() [#64](https://github.com/datalayer/jupyter-server-nbmodel/pull/64) ([@YDawn](https://github.com/YDawn), [@echarles](https://github.com/echarles))

### Maintenance and upkeep improvements

- fix: build with latest jupyterlab [#68](https://github.com/datalayer/jupyter-server-nbmodel/pull/68) ([@echarles](https://github.com/echarles), [@krassowski](https://github.com/krassowski))
- Bump actions/checkout from 4 to 6 [#61](https://github.com/datalayer/jupyter-server-nbmodel/pull/61) ([@echarles](https://github.com/echarles))
- Bump actions/cache from 4 to 5 [#60](https://github.com/datalayer/jupyter-server-nbmodel/pull/60) ([@echarles](https://github.com/echarles))
- Bump actions/upload-artifact from 4 to 6 [#59](https://github.com/datalayer/jupyter-server-nbmodel/pull/59) ([@echarles](https://github.com/echarles))
- Bump actions/download-artifact from 4 to 7 [#58](https://github.com/datalayer/jupyter-server-nbmodel/pull/58) ([@echarles](https://github.com/echarles))
- Bump actions/setup-python from 5 to 6 [#53](https://github.com/datalayer/jupyter-server-nbmodel/pull/53) ([@echarles](https://github.com/echarles))

### Documentation improvements

- Enhancements to README [#69](https://github.com/datalayer/jupyter-server-nbmodel/pull/69) ([@echarles](https://github.com/echarles))

### Contributors to this release

The following people contributed discussions, new ideas, code and documentation contributions, and review.
See [our definition of contributors](https://github-activity.readthedocs.io/en/latest/use/#how-does-this-tool-define-contributions-in-the-reports).

([GitHub contributors page for this release](https://github.com/datalayer/jupyter-server-nbmodel/graphs/contributors?from=2025-10-30&to=2026-07-22&type=c))

@echarles ([activity](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Aecharles+updated%3A2025-10-30..2026-07-22&type=Issues)) | @krassowski ([activity](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Akrassowski+updated%3A2025-10-30..2026-07-22&type=Issues)) | @YDawn ([activity](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3AYDawn+updated%3A2025-10-30..2026-07-22&type=Issues))

## 0.1.1a4

([Full Changelog](https://github.com/datalayer/jupyter-server-nbmodel/compare/v0.1.1a2...740c31d03daa816dd32171da4fd0e3a0d7801093))

### Enhancements made

- feat:support gateway kernel client [#45](https://github.com/datalayer/jupyter-server-nbmodel/pull/45) ([@dualc](https://github.com/dualc))
- Split javascript and python source files [#37](https://github.com/datalayer/jupyter-server-nbmodel/pull/37) ([@echarles](https://github.com/echarles))

### Bugs fixed

- Fix crash when handling a stream after non-stream output [#48](https://github.com/datalayer/jupyter-server-nbmodel/pull/48) ([@krassowski](https://github.com/krassowski))
- Propagate Error to API [#44](https://github.com/datalayer/jupyter-server-nbmodel/pull/44) ([@Darshan808](https://github.com/Darshan808))
- Remove outdated references to [rtc] in README [#32](https://github.com/datalayer/jupyter-server-nbmodel/pull/32) ([@Darshan808](https://github.com/Darshan808))

### Maintenance and upkeep improvements

- Fix build and CI [#50](https://github.com/datalayer/jupyter-server-nbmodel/pull/50) ([@krassowski](https://github.com/krassowski))
- Bump actions/create-github-app-token from 1 to 2 [#36](https://github.com/datalayer/jupyter-server-nbmodel/pull/36) ([@dependabot](https://github.com/dependabot))

### Documentation improvements

- Diagram fix: Kernel doesn't update Y doc, Server does [#41](https://github.com/datalayer/jupyter-server-nbmodel/pull/41) ([@cben](https://github.com/cben))

### Other merged PRs

- demo gift [#40](https://github.com/datalayer/jupyter-server-nbmodel/pull/40) ([@eleonorecharles](https://github.com/eleonorecharles))
- Bump webpack from 5.91.0 to 5.98.0 [#35](https://github.com/datalayer/jupyter-server-nbmodel/pull/35) ([@dependabot](https://github.com/dependabot))
- Bump nanoid from 3.3.7 to 3.3.11 [#34](https://github.com/datalayer/jupyter-server-nbmodel/pull/34) ([@dependabot](https://github.com/dependabot))
- Bump cross-spawn from 6.0.5 to 6.0.6 [#33](https://github.com/datalayer/jupyter-server-nbmodel/pull/33) ([@dependabot](https://github.com/dependabot))

### Contributors to this release

([GitHub contributors page for this release](https://github.com/datalayer/jupyter-server-nbmodel/graphs/contributors?from=2025-02-28&to=2025-10-30&type=c))

[@cben](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Acben+updated%3A2025-02-28..2025-10-30&type=Issues) | [@Darshan808](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3ADarshan808+updated%3A2025-02-28..2025-10-30&type=Issues) | [@dependabot](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Adependabot+updated%3A2025-02-28..2025-10-30&type=Issues) | [@dualc](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Adualc+updated%3A2025-02-28..2025-10-30&type=Issues) | [@echarles](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Aecharles+updated%3A2025-02-28..2025-10-30&type=Issues) | [@eleonorecharles](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Aeleonorecharles+updated%3A2025-02-28..2025-10-30&type=Issues) | [@github-actions](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Agithub-actions+updated%3A2025-02-28..2025-10-30&type=Issues) | [@krassowski](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Akrassowski+updated%3A2025-02-28..2025-10-30&type=Issues)

## 0.1.1a3

([Full Changelog](https://github.com/datalayer/jupyter-server-nbmodel/compare/v0.1.1a2...740c31d03daa816dd32171da4fd0e3a0d7801093))

### Enhancements made

- feat:support gateway kernel client [#45](https://github.com/datalayer/jupyter-server-nbmodel/pull/45) ([@dualc](https://github.com/dualc))
- Split javascript and python source files [#37](https://github.com/datalayer/jupyter-server-nbmodel/pull/37) ([@echarles](https://github.com/echarles))

### Bugs fixed

- Fix crash when handling a stream after non-stream output [#48](https://github.com/datalayer/jupyter-server-nbmodel/pull/48) ([@krassowski](https://github.com/krassowski))
- Propagate Error to API [#44](https://github.com/datalayer/jupyter-server-nbmodel/pull/44) ([@Darshan808](https://github.com/Darshan808))
- Remove outdated references to [rtc] in README [#32](https://github.com/datalayer/jupyter-server-nbmodel/pull/32) ([@Darshan808](https://github.com/Darshan808))

### Maintenance and upkeep improvements

- Fix build and CI [#50](https://github.com/datalayer/jupyter-server-nbmodel/pull/50) ([@krassowski](https://github.com/krassowski))
- Bump actions/create-github-app-token from 1 to 2 [#36](https://github.com/datalayer/jupyter-server-nbmodel/pull/36) ([@dependabot](https://github.com/dependabot))

### Documentation improvements

- Diagram fix: Kernel doesn't update Y doc, Server does [#41](https://github.com/datalayer/jupyter-server-nbmodel/pull/41) ([@cben](https://github.com/cben))

### Other merged PRs

- demo gift [#40](https://github.com/datalayer/jupyter-server-nbmodel/pull/40) ([@eleonorecharles](https://github.com/eleonorecharles))
- Bump webpack from 5.91.0 to 5.98.0 [#35](https://github.com/datalayer/jupyter-server-nbmodel/pull/35) ([@dependabot](https://github.com/dependabot))
- Bump nanoid from 3.3.7 to 3.3.11 [#34](https://github.com/datalayer/jupyter-server-nbmodel/pull/34) ([@dependabot](https://github.com/dependabot))
- Bump cross-spawn from 6.0.5 to 6.0.6 [#33](https://github.com/datalayer/jupyter-server-nbmodel/pull/33) ([@dependabot](https://github.com/dependabot))

### Contributors to this release

([GitHub contributors page for this release](https://github.com/datalayer/jupyter-server-nbmodel/graphs/contributors?from=2025-02-28&to=2025-10-30&type=c))

[@cben](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Acben+updated%3A2025-02-28..2025-10-30&type=Issues) | [@Darshan808](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3ADarshan808+updated%3A2025-02-28..2025-10-30&type=Issues) | [@dependabot](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Adependabot+updated%3A2025-02-28..2025-10-30&type=Issues) | [@dualc](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Adualc+updated%3A2025-02-28..2025-10-30&type=Issues) | [@echarles](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Aecharles+updated%3A2025-02-28..2025-10-30&type=Issues) | [@eleonorecharles](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Aeleonorecharles+updated%3A2025-02-28..2025-10-30&type=Issues) | [@github-actions](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Agithub-actions+updated%3A2025-02-28..2025-10-30&type=Issues) | [@krassowski](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Akrassowski+updated%3A2025-02-28..2025-10-30&type=Issues)

## 0.1.1a2

([Full Changelog](https://github.com/datalayer/jupyter-server-nbmodel/compare/v0.1.1a1...5f76b6cea5278d4ac6648a107c76ef75bc3d9502))

### Enhancements made

- Add execution start and end time metadata for code cells [#29](https://github.com/datalayer/jupyter-server-nbmodel/pull/29) ([@Darshan808](https://github.com/Darshan808))
- Set `execution_state` when executing a cell [#25](https://github.com/datalayer/jupyter-server-nbmodel/pull/25) ([@krassowski](https://github.com/krassowski))

### Contributors to this release

([GitHub contributors page for this release](https://github.com/datalayer/jupyter-server-nbmodel/graphs/contributors?from=2024-07-29&to=2025-02-28&type=c))

[@Darshan808](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3ADarshan808+updated%3A2024-07-29..2025-02-28&type=Issues) | [@github-actions](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Agithub-actions+updated%3A2024-07-29..2025-02-28&type=Issues) | [@krassowski](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Akrassowski+updated%3A2024-07-29..2025-02-28&type=Issues)

## 0.1.1a1

([Full Changelog](https://github.com/datalayer/jupyter-server-nbmodel/compare/bf5719ce10580303de08342073b66e3d579e7cdc...2facfb378e11f8f564593f4329af5c71d7fa67f2))

### Enhancements made

- Preparation for first release [#20](https://github.com/datalayer/jupyter-server-nbmodel/pull/20) ([@fcollonval](https://github.com/fcollonval))
- Add jupyter_client to dep to ensure it contains the needed fix [#17](https://github.com/datalayer/jupyter-server-nbmodel/pull/17) ([@fcollonval](https://github.com/fcollonval))
- Internalize frontend cell executor [#14](https://github.com/datalayer/jupyter-server-nbmodel/pull/14) ([@fcollonval](https://github.com/fcollonval))

### Bugs fixed

- Internalize frontend cell executor [#14](https://github.com/datalayer/jupyter-server-nbmodel/pull/14) ([@fcollonval](https://github.com/fcollonval))
- Fix returning pending input for the correct request [#10](https://github.com/datalayer/jupyter-server-nbmodel/pull/10) ([@fcollonval](https://github.com/fcollonval))

### Documentation improvements

- Optionally depend on server ydoc and docprovider [#21](https://github.com/datalayer/jupyter-server-nbmodel/pull/21) ([@krassowski](https://github.com/krassowski))
- Fix mermaidJS graph [#18](https://github.com/datalayer/jupyter-server-nbmodel/pull/18) ([@fcollonval](https://github.com/fcollonval))

### Other merged PRs

- Multiple enhancements [#9](https://github.com/datalayer/jupyter-server-nbmodel/pull/9) ([@fcollonval](https://github.com/fcollonval))
- Bump actions/github-script from 3 to 7 [#4](https://github.com/datalayer/jupyter-server-nbmodel/pull/4) ([@dependabot](https://github.com/dependabot))
- Update pytest requirement from ~=7.0 to ~=8.2 [#1](https://github.com/datalayer/jupyter-server-nbmodel/pull/1) ([@dependabot](https://github.com/dependabot))

### Contributors to this release

([GitHub contributors page for this release](https://github.com/datalayer/jupyter-server-nbmodel/graphs/contributors?from=2024-05-06&to=2024-07-29&type=c))

[@dependabot](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Adependabot+updated%3A2024-05-06..2024-07-29&type=Issues) | [@fcollonval](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Afcollonval+updated%3A2024-05-06..2024-07-29&type=Issues) | [@github-actions](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Agithub-actions+updated%3A2024-05-06..2024-07-29&type=Issues) | [@krassowski](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3Akrassowski+updated%3A2024-05-06..2024-07-29&type=Issues) | [@Wh1isper](https://github.com/search?q=repo%3Adatalayer%2Fjupyter-server-nbmodel+involves%3AWh1isper+updated%3A2024-05-06..2024-07-29&type=Issues)
