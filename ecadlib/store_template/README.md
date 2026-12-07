# Shared store of confirmed parts

Parts somebody already built with [ecadlib](https://github.com/oliBrowne/PCBLIVINGLIBRARY) and that passed its release
check. ecadlib looks here first: a part that is here and trusted is downloaded, drawn in your own style and checked on
your machine like any part it builds itself.

## Trust

- **checked**: one build passed the full release check (or several builds agree on the pads and pins but not on the
  whole drawing). Never used on its own and never releases anything: ecadlib only compares it with your own build of
  the part, holds the part if they differ, and notes it if they agree.
- **confirmed**: checked, and a second independent build drew exactly the same part: the same pads and pins and the
  same whole drawing (silk, fab, courtyard, text and symbol graphics; the record's `text_hash`), from the same
  sources, spec and package; or a maintainer signed that drawing off; or it is the KiCad library's own entry for that
  exact part number. Independent means two datasheet reads by two different AI models, from two contributors whose
  evidence this store counts (or both from a maintainer's seed run), each made by an ecadlib that is new enough. Two
  people who ran the same code on the same input made one build, not two: a part from ecadlib's standard tables or
  the KiCad libraries is never confirmed by builds, only by a sign-off or as KiCad's own entry. By default ecadlib
  uses only confirmed datasheet-read parts without a person looking; a standard-table or KiCad part it always builds
  itself and only compares with the record. Only a confirmed record's agreement can release a part someone built
  themselves.
- **disputed**: a maintainer marked it after a concrete report of a difference: compared only, never used, until a
  maintainer has settled it.
- **withdrawn**: never used. A library that holds a part built from a withdrawn record (or released by its agreement)
  is held on its next run that can read this store's withdrawn list, and every ecadlib publisher refuses the part. A
  library that cannot read the list (the store switched off, or not reached for 30 days) holds such parts until a
  person releases them.

EasyEDA pointer records (an LCSC number and hashes, no drawing) are informational only: nothing checks their claim
yet, so they are never confirmed, never used and never a second opinion, and only a maintainer adds them.

What this store claims is "passed the release check, and N independent builds agree". No automatic check can prove a
footprint matches its datasheet: check before you order boards. A build is a contributor's word: nothing proves that
a second GitHub account ran a second build, so a confirmation is only as strong as the review that merged it. That is
why `store.json` `"trusted"` lists whose evidence counts. A new store counts its maintainers' only; the maintainers
add a contributor's name once they know their builds (`"trusted": null` counts everyone's).

## Layout

```
store.json                 name, format, the ecadlib it needs, maintainers
index/<ab>.json            1/256 of the parts each, by a hash of the part number
parts/<ab>/<key_id>.json   one record per part
withdrawn.json             what was pulled, when and why
withdrawn/                 the withdrawn records, kept for the record
ecadlib-version.txt        the ecadlib version the pull-request check installs
.github/                   the checks (workflows), the issue and pull-request templates, CODEOWNERS
```

Privacy: a lookup first fetches one index file, which is one 1/256 slice of the store and does not name the part. When
the part IS in the store, the lookup then fetches that part's record, and the record's file name identifies the part:
GitHub then learns which part was looked up. A part that is not in the store is not revealed. `[store] mode =
"snapshot"` downloads the whole store as one zip instead (attached to the `snapshot` release every week) and reveals
nothing about single parts. The zip says when it was made. A withdrawal reaches snapshot users with the next weekly
zip, so up to a week later than online users; ecadlib builds nothing from a snapshot made more than 9 days ago, or
from one that does not say when it was made, and after 30 days it holds the parts that were built from it.

## Maintainer checklist

The checks only bind once the repository is set up like this (Settings of the repository on GitHub):

1. `.github/CODEOWNERS` names the maintainers' GitHub accounts (`ecadlib store-repo init --maintainer NAME` writes
   them; replace `@MAINTAINERS` otherwise). It makes every file outside `parts/` and `index/` theirs to review.
2. Settings -> Branches (or Rules -> Rulesets) -> a rule for the default branch with:
   - Require a pull request before merging, with at least 1 approval;
   - Require review from Code Owners;
   - Require status checks to pass before merging: `verify`;
   - Do not allow bypassing the above settings (include administrators); block force pushes and deletions.
3. Settings -> Actions -> General: "Require approval for all outside collaborators" for fork pull request workflows,
   and "Read repository contents" as the default workflow permissions.
4. Review every change outside `parts/` and `index/` by hand, above all `.github/`: a pull request's `verify` check runs
   that pull request's OWN copy of the workflows, so a green check proves nothing about a change to them. `verify`
   prints a WARNING line when a pull request touches `.github/`.
5. `ecadlib-version.txt` pins the ecadlib the pull-request check and the weekly snapshot install (read from the base
   branch, never from the pull request). Bump it after a new ecadlib release has passed the nightly re-check, which
   always runs the newest release.
6. Keep the weekly snapshot running: GitHub switches a scheduled workflow off after 60 days without activity in the
   repository. When it stops, snapshot users stop getting parts from the store after 9 days.
7. `store.json` `"trusted"` starts as the maintainers only. Add a contributor's GitHub name when you know their
   builds; take it out again (and run `ecadlib store-repo index .`) if you stop trusting them.

## Taking part

Report a wrong part with the "Report a wrong part" issue form (or `ecadlib store report`). To share parts you built,
see CONTRIBUTING.md. Licences: NOTICE.md.
