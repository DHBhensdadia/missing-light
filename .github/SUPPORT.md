# Help with Missing Light

Start with the [0.2.0 release](https://github.com/DHBhensdadia/missing-light/releases/tag/v0.2.0), [installation guide](../docs/release.md) and [worked investigation](../docs/investigations.md). The [atlas](../docs/atlas.md) is for exploring tools and reports. Use the [local workspace](../docs/workspace.md) or the command line for analysis.

## If something goes wrong

- **A possible vulnerability or disclosure** belongs in [private reporting](SECURITY.md). Keep details out of issues, pull requests and public logs.
- **Missing data, a failed integrity check or an unexpected scientific result** warrants a pause. Stop writing to the affected study. Retain originals, requests, versions and verified snapshots privately. Review the [operator checks](maintenance/README.md) and [recovery procedure](../docs/snapshots.md) before continuing. A version switch cannot recover overwritten files.
- **Ordinary questions and reproducible defects** can go to [GitHub Issues](https://github.com/DHBhensdadia/missing-light/issues). Search first. Include the release, operating system, Python version, steps using the bundled example or invented numbers, expected outcome and actual outcome. For a browser problem include its version and the input method. For an analysis problem include units, time convention and any mask. If a check failed, the stage name is usually enough to start.

Issues are public. Leave out personal paths, observations, target names, databases, log dumps, screenshots of private work, credentials and contact details. Never upload a study to get help. A useful example would be “On 0.2.0, excluding sample 105 in the worked three-band example still produced a depth with a minimum of three samples.”

The software is exploratory. Review [scientific limits](../docs/candidate.md#what-the-checks-establish) before interpreting an alert. A discrepancy can be worth reporting even when a command succeeds.
