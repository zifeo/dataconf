# Releases

dataconf is installed into programs it knows nothing about. Those programs choose their Python, run their own type checker, and receive whatever file PyPI serves under the name. A wrong release is hard to take back, since a version number on PyPI is used once.

Three questions follow. Where does the package run and beside what, what does it tell the tools around it, and how does a change on `main` become a version that a stranger can trust?

## Supported Python versions

A new Python has broken the library before its own code changed. Issue #27 reports an import error that appeared with Python 3.10 in a dependency, and pull request #267 had to replace a sentinel of `dataclasses` for Python 3.15. Support is therefore something the test suite shows, version by version.

The minimum moves when keeping an old Python costs more than it brings. Pull request #278 raised it once Python 3.10 had reached its end of life and the patched `filelock`, a development dependency, asked for 3.11. It also let the library read TOML with `tomllib` alone, without a backport.

**§ <a id="bnhevz9n8">bnhevz9n8</a> dataconf runs on Python 3.11 and later.**

- (a) Every change that reaches `main` is tested on each Python version that the package metadata lists.

The README states the minimum, and the metadata of the package carries it to installers. An older Python loses the new releases and keeps the old ones: asked for `dataconf` without a version, `uv` on Python 3.10 picks 4.0.0, the last release that supports it.

## Beside other packages

A program installs dataconf together with packages that share its dependencies, and an installer accepts one version of each. Issue #144 shows the cost of a narrow range: dataconf 2.5.0 asked for exactly `pyparsing==2.4.7`, `moto[glue]` for 3.0.7 or later, and nobody could install the two together.

**§ <a id="y4cfg6yv7">y4cfg6yv7</a> Each dependency in the package metadata states a minimum version, and a maximum only where a later version is known to break dataconf.**

The range of a library binds every program that uses it, and a program that needs an older version can pin it on its own. A maximum written in advance guards against a version that does not exist yet, at the price of the conflict of issue #144. That design lost. Its merit is real: a future major version of a dependency can break installed programs until dataconf reacts, with a fix or with the maximum that the law then allows.

## Types for the caller

Issue #37 shows what a package without type information costs its users: mypy answers "missing library stubs or py.typed marker" and skips the library, unless each project silences it. Pull request #38 added the marker. Wrong types cost as much as missing ones, as issue #64 showed: `dataconf.dict` was declared to take a `str`, so the checker refused the very dict the function exists for.

**§ <a id="fdq8qwg3a">fdq8qwg3a</a> The package ships the types of its functions, so that mypy and Pyright accept, with no extra setting, a program that loads a config and reads its fields.**

The two checkers are those of the two issues, and they fail in different ways. Where a function does not say what it returns, mypy asks nothing more, while Pyright works out a type from the code inside and reports every field read from it. The functions that load therefore state their return type. What a loader argument accepts is told in [sources](sources.md). A program that parses a tree with pyhocon and hands it to `dataconf.parse` also meets the types of pyhocon, which pyhocon does not declare, and Pyright reports what it guesses of them.

## From a change to a version

The number of a release tells a user what an upgrade may cost. In pull request #25 the maintainer set the meaning, taken from semantic versioning: major "when you make incompatible API changes", minor for added functionality, patch for fixes. At first a person wrote the kind of bump in the merge message. Pull request #39 replaced that with conventional commits, whose prefix already says what a change is, and pull request #273 handed the calculation to release-please.

**§ <a id="j3fw7bh4j">j3fw7bh4j</a> The commits merged since the last release decide the next version by semantic versioning, unless one of them names the version with `Release-As`.**

- (a) If the title of a pull request is not a conventional commit, then its title check fails.

- (b) A change that raises the minimum Python version counts as compatible.

A `fix` raises the patch number, a `feat` the minor one and a breaking change the major one. The title matters because a pull request is squashed on merge and its title becomes the commit, so a title nobody can classify is a change missing from the version and from the changelog. `Release-As` is the way for the maintainer to overrule the calculation, and pull request #290 used it "to make the next release a patch".

A major version announces an incompatible API, and a higher minimum leaves the API as it was. Installers protect the programs on an older Python, which keep the last release that supports them. The minimum rose in 3.3.0, 3.7.1 and 4.0.1, and none of these is a major version. Many projects mark such a change as breaking, and that reading lost: a major version would tell every user to review their code for a change that asks nothing of it.

## Publishing

Merging a change and releasing it are two decisions. Pull request #39 asked that "feature and release should not be mixed into the same pull requests", and the README describes the result: each merge updates one release pull request, and merging that one publishes.

```mermaid
stateDiagram-v2
  [*] --> proposed: a change is merged
  proposed --> proposed: another change is merged
  proposed --> tagged: the release pull request is merged
  tagged --> published: the files are built, attested and uploaded
  tagged --> tagged: the attestation or the identity fails
  tagged --> published: a person runs the workflow with the tag
  published --> [*]
```

**§ <a id="bdb008m2v">bdb008m2v</a> A release is proposed by a pull request, tagged when that pull request is merged, and published once PyPI serves its files.**

| row | from | step | when | to | what stays |
| --- | --- | --- | --- | --- | --- |
| (a) | none or proposed | a change is merged into `main` | the change calls for a new version | proposed | one release pull request, which holds the version number and the changelog |
| (b) | proposed | the release pull request is merged | a maintainer decides to release | tagged | the merged commit, which the tag names |
| (c) | tagged | the run that made the tag builds it, attests the files and uploads them | every step succeeds | published | the tag |
| (d) | tagged | the same run, or a run by hand | the attestation fails, or PyPI refuses the identity | tagged | the tag, and no file of that version on PyPI |
| (e) | tagged | a person runs the Release workflow with the tag | every step succeeds | published | the tag |

A tag and its publication can come apart, which is why "tagged" is a state of its own. The 4.0.0 release was tagged on GitHub, then its upload failed because PyPI did not know the workflow yet, and GitHub refused to run the failed job again. Pull request #277 added the run by hand, and 4.0.0 reached PyPI that way.

**§ <a id="dsnmvt9rc">dsnmvt9rc</a> The tag of a release is its version number after the letter `v`, as in `v4.1.0`.**

The README gives the form, "tags `vX.Y.Z`", and every version up to 3.7.1 has it. People pin a git tag and build the address of a release from it. 4.0.0 and 4.0.1 were tagged `dataconf-v4.0.0` and `dataconf-v4.0.1`, because release-please puts the name of the package first unless its configuration says otherwise. That name tells apart the packages of a shared repository, and this one holds a single package. release-please also finds the last release by its tag, so the form of its configuration and the form of the tags must agree, or it counts old changes again. No tag of the last release has the form `v4.0.1`, so `bootstrap-sha` in the configuration names the commit of that release, and the count starts there. release-please ignores it once a release has a tag of this form. `test_release_tags` holds the configuration.

## Trusting a release

A long-lived PyPI token can leak, and whoever holds it can publish. Pull request #273 removed it: "Publish uses PyPI Trusted Publishing (OIDC) and build provenance attestations, no `PYPI_TOKEN`". PyPI then accepts an upload because of where it comes from.

**§ <a id="cwx3g1f6s">cwx3g1f6s</a> The Release workflow publishes to PyPI under its own short-lived identity, by Trusted Publishing.**

- (a) If PyPI does not grant that identity, then the publication fails.

Left to its default, `uv publish` tries the identity and carries on without it. Pull request #290 requires it instead, "so a release fails if OIDC is unavailable". The release then stays tagged, and the run by hand can publish it once the identity works.

**§ <a id="xq9rcgjgn">xq9rcgjgn</a> Every file the Release workflow publishes carries a signed GitHub attestation that names the workflow run that built it.**

With it, a user can check that a file served by PyPI came out of this repository, by running `gh attestation verify <file> -R zifeo/dataconf`. The files are attested before they are published, so a failed attestation leaves nothing on PyPI. The attestation leads to the run rather than to the tag: for a tag published by hand, the commit it records is the one the workflow was started from.

## Asking for the version

**§ <a id="mcbwj7jan">mcbwj7jan</a> `dataconf.__version__` is the version that the metadata of the package declares.**

A program that reports its environment or a person who files an issue needs the version from inside Python. Pull request #10 added the attribute for that, as "pretty common". The number is written in `pyproject.toml` and in `dataconf/version.py`, and pull request #273 lets release-please change both in the release pull request, so that they move together.
