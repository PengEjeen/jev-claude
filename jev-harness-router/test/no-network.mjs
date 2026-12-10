// Preloaded into the test workers and every Node process they start. Tests that need a
// provider stub `fetch` themselves, which takes precedence over this.
//
// Only Node processes are covered. A shell script or other program a test starts can still reach
// the network; tests run those against fakes on PATH.
import dgram from "node:dgram";
import net from "node:net";

const blocked = (target) => new Error(`Network access is blocked in tests: ${target}`);

globalThis.fetch = async (input) => {
  throw blocked(input?.url ?? input);
};

const connect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...args) {
  // net.connect() passes its arguments through as one normalized array.
  const [first, second] = Array.isArray(args[0]) ? args[0] : args;
  // Local pipes (tsx and the test runner use them) are not the network.
  const isPipe = typeof first === "string" ? Number.isNaN(Number(first)) : Boolean(first?.path);
  if (!isPipe) throw blocked(typeof first === "object" ? `${first.host}:${first.port}` : `${second}:${first}`);
  return connect.apply(this, args);
};

for (const method of ["send", "connect"]) {
  dgram.Socket.prototype[method] = () => {
    throw blocked("udp");
  };
}
