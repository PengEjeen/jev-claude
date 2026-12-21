"""Per-feature counts for the hidden feature files (the runner reads the one JEV_INTEGRATION_TESTS line)."""
import collections


def pytest_terminal_summary(terminalreporter):
    counts = collections.defaultdict(lambda: [0, 0])  # file -> [passed, total]
    for outcome, reports in terminalreporter.stats.items():
        for r in reports:
            name = getattr(r, "nodeid", "").split("::")[0].rsplit("/", 1)[-1]
            if name.startswith("test_feature_") and (r.when == "call" or outcome == "error") and outcome != "skipped":
                counts[name][1] += 1
                counts[name][0] += outcome == "passed"
    for name, (p, t) in sorted(counts.items()):
        terminalreporter.write_line("FEATURE_TESTS %s=%d/%d" % (name[len("test_feature_"):-3], p, t))
    terminalreporter.write_line("JEV_INTEGRATION_TESTS=%d/%d" % (sum(p for p, _ in counts.values()), sum(t for _, t in counts.values())))
