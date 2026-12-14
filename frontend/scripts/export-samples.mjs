// Copies the saved briefs in ../samples into public/demo/ so the static
// (Vercel) version can show them without a server. Run automatically
// before `npm run build:static`. If ../samples isn't available, the
// committed files in public/demo/ are used as they are.
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const samplesDir = join(here, "..", "..", "samples");
const outDir = join(here, "..", "public", "demo");

if (!existsSync(samplesDir)) {
  console.log("export-samples: ../samples not found, keeping existing public/demo files");
  process.exit(0);
}

mkdirSync(join(outDir, "samples"), { recursive: true });
const read = (p) => (existsSync(p) ? readFileSync(p, "utf-8") : null);
const list = [];

for (const name of readdirSync(samplesDir).sort()) {
  const dir = join(samplesDir, name);
  const briefText = read(join(dir, "brief.json"));
  if (!briefText) continue;
  const brief = JSON.parse(briefText);
  const transcript = JSON.parse(read(join(dir, "transcript.json")) || "[]");
  const markdown = read(join(dir, "brief.md"));
  writeFileSync(join(outDir, "samples", `${name}.json`), JSON.stringify({ name, brief, markdown, transcript }));
  list.push({
    name,
    role: brief.role,
    location: brief.location,
    outlook: brief.hiring_outlook.rating,
    generated_at: brief.generated_at,
  });
}

writeFileSync(join(outDir, "samples.json"), JSON.stringify(list, null, 2));
console.log(`export-samples: wrote ${list.length} briefs to public/demo/`);
