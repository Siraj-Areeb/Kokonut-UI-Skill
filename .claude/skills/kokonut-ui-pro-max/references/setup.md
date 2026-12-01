# Setting up Kokonut UI in a project

Skip any step already done (`scripts/doctor.py` shows which). Use the project's package manager: `npx`, `pnpm dlx`, `bunx --bun` or `yarn dlx`. In a monorepo, run from the app workspace or pass `-c <path>`.

1. **React 19 and Tailwind CSS v4** are required. Ask the user before upgrading either.
2. **components.json.** If missing: `npx shadcn@latest init`. This edits project files (config, global CSS, utils), so tell the user first.
3. **Registry.** Add to `components.json`, keeping existing entries:
   ```json
   {
     "registries": {
       "@kokonutui": "https://kokonutui.com/r/{name}.json"
     }
   }
   ```
4. **`cn` helper**, if the utils file lacks it: `npx shadcn@latest add https://kokonutui.com/r/utils.json`
5. **Add a component:** `npx shadcn@latest add @kokonutui/<name>`. It lands in `components/kokonutui/` (under `src/` if the aliases point there).

Without the namespace: `npx shadcn@latest add https://kokonutui.com/r/<name>.json`

## When something breaks

| Symptom | Check |
|---------|-------|
| Unknown registry `@kokonutui` | Step 3 |
| 404 on a name | Pro component, renamed or removed. Run `search.py --show <name>`; the catalog may be stale |
| `Cannot find module '@/lib/utils'` | Step 4, and the `@/*` path alias in tsconfig (Vite needs it in the Vite config too) |
| `Cannot find module 'next/...'` | The component uses Next.js; replace those imports |
| Unstyled or half-styled | Tailwind v4 set up, global CSS imported, shadcn theme variables present |
| Hydration mismatch | `search.py "hydration" --rules` |

## Optional: live data over MCP

This skill works offline. For always-current registry access, Kokonut UI documents the shadcn MCP server (`npx shadcn@latest mcp`) and its own remote server (`https://kokonutui.com/mcp`). Adding a server changes the user's agent configuration, so only do it when they ask.

Official guide: https://kokonutui.com/docs/agents
