# Night log

Overnight work on cxscale, on branch `claude/night-review-1797917687` from `main` at `d70ecd2` (CXscale 1.2.0, which
still needs its `v1.2.0` tag). No merge, pull request, release, tag or version bump; `main` is untouched. Commits say
`[skip ci]`; pushing a `claude/*` branch doesn't start GitHub Actions here anyway (CI runs on pull requests and on
pushes to `main`).

## Decisions taken without asking

- **The repo's to-do list:** there is none: no TODO/FIXME comments, no to-do file and no open issues. The work
  comes from the rest of the list (review, tests, coverage, speed, error messages).
- **Where it goes:** everything stays on this branch for Xander to look at; nothing is merged.

## Done

### 1. Jumpers got no clearance on their inside walls (fit)

Found in the line-by-line review of `library/walls.py`. The places a stud of the brick below goes were looked for on
a grid lined up with the part's own top studs. A jumper's one stud sits half a pitch off, so the grid missed every
real place:

| Part | Places before | After |
| --- | --- | --- |
| 3794b, jumper 1 x 2 | 0 | 2 |
| 87580, jumper 2 x 2 | 0 | 4 |
| 15573, jumper 1 x 2 (newer) | 1 | 2 |

So jumpers sat tighter on the brick below than plain plates (3023 has 2, 3022 has 4). Now, across a part a whole
number of studs wide, the grid starts half a pitch in from its edge, which is where the studs below always are; a
part with something sticking out keeps to its studs as before. 3001 (8), 3003 (4), 2357 (3), 3005 (1), 3023 (2)
and 3022 (4) are unchanged. The cut version is now 25, so parts are cut again once.

Tests: a synthetic jumper (fails before, passes after), a part with a nub keeps its studs' grid, and the real walls
test now covers the three jumpers (16 real tests pass).
