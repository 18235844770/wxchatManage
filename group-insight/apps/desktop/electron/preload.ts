import { contextBridge } from "electron";

function argument(name: string): string {
  const prefix = `--${name}=`;
  const found = process.argv.find((item) => item.startsWith(prefix));
  return found ? found.slice(prefix.length) : "";
}

contextBridge.exposeInMainWorld("groupInsight", {
  apiBase: `http://127.0.0.1:${argument("group-insight-port") || "8000"}`,
  token: argument("group-insight-token"),
});
