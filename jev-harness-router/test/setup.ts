const guard = new URL("./no-network.mjs", import.meta.url).href;
await import(guard);
process.env.NODE_OPTIONS = [process.env.NODE_OPTIONS, `--import=${guard}`].filter(Boolean).join(" ");
delete process.env.TYPESAFE_API_KEY;
delete process.env.INFERENCE_API_KEY;
