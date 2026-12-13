import { appendAll, loadArm, parseArgs, renderTable, USAGE, type Skipped } from "../src/eval-harbor.ts";
import { summarize, type Trial } from "../src/eval-metrics.ts";

let args;
try {
  args = parseArgs(process.argv.slice(2));
} catch (e) {
  console.error(`${(e as Error).message}\n${USAGE}`);
  process.exit(2);
}

const trials: Trial[] = [];
const skipped: Skipped[] = [];
try {
  for (const arm of args.arms) {
    const loaded = loadArm(arm.dirs, {
      arm: arm.name,
      solvedKeys: args.solvedKeys,
      mergeReadyKeys: args.mergeReadyKeys,
      trustworthyKeys: args.trustworthyKeys,
    });
    appendAll(trials, loaded.trials);
    appendAll(skipped, loaded.skipped);
  }
} catch (e) {
  console.error((e as Error).message);
  process.exit(1);
}

const [first, second] = args.arms;
if (!first || !second) process.exit(2);
const summary = summarize(trials, first.name, second.name, { k: args.k });
console.log(args.json ? JSON.stringify({ summary, skipped }, null, 2) : renderTable(summary, first.name, second.name, skipped.length));
