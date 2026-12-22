# Pre build checks

Run these before writing any code. They decide whether the project premise holds.
All earlier novelty research was done without GitHub access (every API call
returned HTTP 403), so nothing below is settled yet.

Record the result of each check with the date and the exact query used. If a
check fails, say so and stop rather than building around it.

## Gate 1: does the simulator already exist

Search GitHub for each of these, and note the top results:

- `stablecoin reserve simulator`
- `stablecoin redemption run`
- `stablecoin stress test monte carlo`
- `MAS stablecoin`
- `peg stability simulation`

Also check PyPI and npm for: `pegstress`, `stablecoin-stress`, `pegwatch`,
`stablesim`, `reserve-stress`.

Pass condition: nothing public models reserve adequacy under a redemption run
with configurable regulatory parameters. Partial overlap is fine and should be
cited in the README. A direct match means pick a different project.

## Gate 2: is the MAS rule set still a draft

Check mas.gov.sg for the outcome of the Payment Services Act stablecoin
consultation that ran 1 Sep to 16 Oct 2026. As of 17 Dec 2026 no legislation
date was found.

This does not block the build. It changes the README wording and which
parameter defaults ship. If the rules were finalised, read the final text and
update the parameter defaults before week 3.

## Gate 3: confirm the data is reachable and licensed

- Hit the MAS API Gateway and confirm which endpoints serve SGS yields, MAS
  bill yields and SORA. The portal pages did not list these endpoints, so the
  exact set is unknown.
- Confirm the Singapore Open Data Licence v1.0 terms still allow commercial
  reuse with attribution, and note the clause that forbids implying MAS
  endorsement.
- Fall back to data.gov.sg if the API Gateway needs an institutional account.

Do not use SGX market data. Its redistribution terms under the Data Direct
policy effective 1 July 2026 could not be confirmed.

## Gate 4: for the second project only

Before starting the SAFR harness, check GitHub for `SAFR`,
`disposition engine`, `governance envelope`, `agentic finance conformance`.
Open MetaMynd's `agentsafe-http-gateway` and establish whether its "SAFR 17"
label refers to the MAS paper at all. Read the issues and roadmap of
`airmkit` on GitHub, since only its PyPI README was read.

Also check the MAS, BuildFin.ai and Future of Finance Institute pages for any
released SAFR schema, reference code or Agentic Money Sandbox material. MAS
plans an agentic AI consultation in 2027, so this gate can close at any time.
