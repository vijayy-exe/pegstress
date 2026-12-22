## Prompt 1 (paste now)

Read CLAUDE.md, PREBUILD_CHECKS.md and PROJECT_SPEC.md in this repo.

Run gates 1 to 3 from PREBUILD_CHECKS.md only. Record every result in docs/prebuild.md with the date and the exact query used. Then stop and report. Write no project code in this pass. If gate 1 finds a direct match for the simulator, say so plainly and stop.

## Prompt 2 (send only if gate 1 passes)

Gate results are in docs/prebuild.md and I have reviewed them. Start week 1 of PROJECT_SPEC.md: the C++ path engine with Poisson arrivals and a single bucket waterfall, the pybind11 binding, and tests on both sides. Use the scaffold already in the repo. Commit when the week 1 tests pass, then stop and show me the test output.

## Prompt 3 onward

For each later week send: "Do week N of PROJECT_SPEC.md. Run the full test suite before you commit and show me the output."
