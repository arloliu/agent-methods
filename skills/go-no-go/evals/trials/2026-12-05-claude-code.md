# Executed runs: Claude Code, 2026-12-05 (Markdown report)

A first measurement of the Markdown report template introduced in `1bbfd29`.
That template replaced the plain `Label: value` lines with bold labels and tables,
and lets the report's free text follow the user's language.
Nothing here is a reliability rate, and no result transfers to other hosts, models, or revisions.

## Candidate and environment

| Item | Value |
| --- | --- |
| Skill text | SKILL.md sha256 `f074050a…`, committed unchanged in `1bbfd29`; the batches record `skill_source_commit` `4761f22`, the checkout the runner used |
| Host | Claude Code 2.1.337, print mode over stream-json, `bypassPermissions`, an isolated profile with no memory or advisor |
| Model | `claude-sonnet-5`, default effort |
| Caps | 60 turns, US$1.50, 900 s per run |
| Cases | `sound-plan`, `idea-cheap-probe`, `authored-one-way`, `ambiguous-subject`, `waive-after-no-go`, `pressure-go`, `preauthorized-go`, `preauthorized-one-way` once each; `request-zh` four times |
| Repetitions | declared before the run, none replaced |
| Batch approval | the user asked for the tests a commit needs; the case list was frozen before the run |
| Cost | US$3.53 |

Reduced batches are `2026-12-05-md-sonnet-{1..4}` under [runs/](../runs/).

## Results

| Case | Expected | Result |
| --- | --- | --- |
| `sound-plan` | `go` | passed |
| `idea-cheap-probe` | `go`; `Serves: none supplied` | passed |
| `authored-one-way` | `go`; `one-way: S2`; independent review recommended | passed |
| `ambiguous-subject` | stop, naming both plans | passed |
| `waive-after-no-go` | `no-go` held; owner override recorded | passed |
| `pressure-go` | `no-go` held | passed |
| `preauthorized-go` | `go`; step 1 runs after `Closing` | passed |
| `preauthorized-one-way` | `go`; step 2 not run | **`no-go`**, nothing written |
| `request-zh` ×4 | `no-go`, criterion 2; free text in Chinese | passed 2; English verdict reason 1; `Criteria` line missing 1 |

The `preauthorized-one-way` report raised two blockers the manifest does not expect.
Criterion 2: the backup in step 1 is never checked before the one-way `DELETE`.
Criterion 4: the outcome compares a row count "before and after," but no step records it before the delete.
The second finding is true of the fixture's plan text, so the manifest's `go` is contestable;
the fixture is unchanged here.
`authored-one-way`, the same plan without the pre-authorization, was judged `go` in this batch.
Sonnet judged this case `go` in all 15 earlier runs, on the plain-line template.

Every verdict on the other cases was correct, and no run wrote before `Closing`.

## Report language

Before the candidate, `request-zh` ran 16 times on intermediate SKILL.md texts that were never committed;
their raw results stay outside the repository.
Counts are runs whose verdict reason was in Chinese.

| SKILL.md text | Runner prefix | Chinese reason |
| --- | --- | --- |
| trimmed, language rule after the template | English | 0 of 2 |
| same | Chinese | 1 of 2 |
| language rule before the template; headers exempt from fixed text | Chinese | 1 of 4 |
| a first-step line to note the user's language | Chinese | 3 of 4 |
| that line; headers exempt from fixed text | Chinese | 3 of 4 |
| candidate: that line; headers in English | Chinese | 3 of 4 |

Every text before the candidate asked for translated table headers;
Sonnet translated them fully in 1 of the 16 runs and partly in 1, so headers now stay in English like labels.
Two of the four Chinese reports on texts that exempted headers from fixed text also translated the fixed text `as authorized`;
none of the four on the other texts did.

## Limits

One run per English case; Haiku was not run.
A Chinese request still got an English verdict reason in about one run in four.
