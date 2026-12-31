// Reads our map with a key, makes a typed client from it with the SDK's own generator, checks `check.ts` against
// those types with TypeScript, and runs it. Nothing about our address is known here but the address and the key.
import { execFileSync } from "node:child_process";
import { copyFileSync, mkdirSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { generateClientSdkVersionTwoPointZero } from "@osdk/generator";

const here = dirname(fileURLToPath(import.meta.url));
const made = join(here, "made", String(process.pid));
const { PX_SDK_ADDRESS, PX_SDK_ONTOLOGY, PX_SDK_KEY } = process.env;

async function map() {
  const url = `${PX_SDK_ADDRESS}/api/v2/ontologies/${PX_SDK_ONTOLOGY}/fullMetadata`;
  const answer = await fetch(url, { headers: { authorization: `Bearer ${PX_SDK_KEY}` } });
  if (!answer.ok) throw new Error(`the map: ${answer.status} ${await answer.text()}`);
  return answer.json();
}

const files = {
  mkdir: async (path, options) => void mkdirSync(path, options),
  readdir: async (path) => readdirSync(path),
  writeFile: async (path, text) => {
    mkdirSync(dirname(path), { recursive: true });
    writeFileSync(path, text);
  },
  readFile: (path) => readFile(path, "utf8"),
};

try {
  await generateClientSdkVersionTwoPointZero(await map(), "projectx-check/1", files, join(made, "business"), "module");
  copyFileSync(join(here, "check.ts"), join(made, "check.ts"));
  writeFileSync(
    join(made, "tsconfig.json"),
    JSON.stringify({
      compilerOptions: {
        target: "es2022",
        lib: ["es2023", "dom", "esnext.disposable"],
        module: "nodenext",
        moduleResolution: "nodenext",
        strict: true,
        skipLibCheck: true,
        outDir: "out",
        rootDir: ".",
        types: ["node"],
      },
      include: ["check.ts", "business/**/*.ts"],
    }),
  );
  writeFileSync(join(made, "package.json"), JSON.stringify({ type: "module" }));
  const tsc = join(here, "node_modules", "typescript", "bin", "tsc");
  execFileSync(process.execPath, [tsc, "-p", made], { stdio: "inherit" });
  await import(pathToFileURL(join(made, "out", "check.js")).href);
} finally {
  rmSync(made, { recursive: true, force: true });
}
