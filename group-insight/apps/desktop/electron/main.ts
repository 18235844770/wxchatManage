import { app, BrowserWindow } from "electron";
import { spawn, ChildProcess } from "child_process";
import crypto from "crypto";
import fs from "fs";
import http from "http";
import path from "path";

let backend: ChildProcess | null = null;
const port = process.env.GROUP_INSIGHT_PORT || "8010";
const token = process.env.GROUP_INSIGHT_TOKEN || crypto.randomBytes(24).toString("hex");

function repoRoot(): string {
  return path.resolve(__dirname, "../../..");
}

function pythonCommand(): { command: string; args: string[] } {
  const bundled = path.join(process.resourcesPath, "backend", "group-insight-backend.exe");
  if (app.isPackaged && fs.existsSync(bundled)) return { command: bundled, args: [] };
  const venv = path.join(repoRoot(), "services", "backend", ".venv", "Scripts", "python.exe");
  return {
    command: fs.existsSync(venv) ? venv : "python",
    args: ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", port, "--no-access-log"],
  };
}

function waitForHealth(): Promise<void> {
  return new Promise((resolve, reject) => {
    const started = Date.now();
    const tick = () => {
      const request = http.get(`http://127.0.0.1:${port}/health`, (response) => {
        response.resume();
        if (response.statusCode === 200) resolve();
        else retry();
      });
      request.on("error", retry);
    };
    const retry = () => {
      if (Date.now() - started > 30000) reject(new Error("backend health timeout"));
      else setTimeout(tick, 300);
    };
    tick();
  });
}

async function createWindow() {
  const win = new BrowserWindow({
    width: 1280,
    height: 860,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      additionalArguments: [`--group-insight-token=${token}`, `--group-insight-port=${port}`],
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  const devUrl = process.env.VITE_DEV_SERVER_URL;
  if (devUrl) await win.loadURL(devUrl);
  else await win.loadURL(`http://127.0.0.1:${port}/`);
}

app.whenReady().then(async () => {
  const command = pythonCommand();
  const dataDir = path.join(repoRoot(), "data");
  fs.mkdirSync(dataDir, { recursive: true });
  backend = spawn(command.command, command.args, {
    cwd: path.join(repoRoot(), "services", "backend"),
    env: {
      ...process.env,
      GROUP_INSIGHT_HOST: "127.0.0.1",
      GROUP_INSIGHT_PORT: port,
      GROUP_INSIGHT_TOKEN: token,
      GROUP_INSIGHT_DATA_DIR: dataDir,
      GROUP_INSIGHT_STATIC_DIR: app.isPackaged ? path.join(process.resourcesPath, "frontend") : "",
    },
    windowsHide: true,
  });
  await waitForHealth();
  await createWindow();
});

app.on("window-all-closed", () => {
  if (backend) backend.kill();
  if (process.platform !== "darwin") app.quit();
});
