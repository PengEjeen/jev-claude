import { closeSync, fstatSync, openSync, readSync } from "node:fs";

const CHUNK_BYTES = 64 * 1024;

/**
 * The file's lines, newest first, read backwards a chunk at a time and never more than `limit`
 * bytes. Lines are split on bytes, so a multibyte character cut by a chunk boundary stays whole,
 * and a long line is joined once, not copied again for every chunk. At the cap the last line
 * yielded is cut in half: it does not parse and a caller skips it like any bad line.
 */
export function* linesBackwards(path: string, limit: number): Generator<string> {
  const fd = openSync(path, "r");
  try {
    let position = fstatSync(fd).size;
    const floor = Math.max(0, position - limit);
    // The pieces of the line being read, in file order. They all lie after any newline seen.
    let pieces: Buffer[] = [];
    while (position > floor) {
      const length = Math.min(CHUNK_BYTES, position - floor);
      position -= length;
      const chunk = Buffer.alloc(length);
      const count = readSync(fd, chunk, 0, length, position);
      let end = count;
      for (let index = end - 1; index >= 0; index--) {
        if (chunk[index] !== 0x0a) continue;
        yield Buffer.concat([chunk.subarray(index + 1, end), ...pieces]).toString("utf8");
        pieces = [];
        end = index;
      }
      pieces.unshift(chunk.subarray(0, end));
    }
    yield Buffer.concat(pieces).toString("utf8");
  } finally { closeSync(fd); }
}
