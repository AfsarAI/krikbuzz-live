# Krikbuzz Live — Frontend Foundation

React 19 + Vite + TypeScript frontend shell using Vanilla CSS design tokens, React Router, TanStack Query, and `lucide-react`.

## Scripts

```bash
npm run dev        # Vite dev server on http://localhost:5173 (proxies /api to :8000 when VITE_API_BASE_URL is empty)
npm run typecheck  # TypeScript project check (tsc -b --noEmit)
npm run lint       # ESLint check
npm run build      # Production typecheck + Vite bundle
npm run preview    # Preview built dist/ locally
```

## Environment Variables

Set `VITE_API_BASE_URL` (e.g. `http://localhost:8000`) to make direct cross-origin requests to the FastAPI backend, or leave it empty to use the Vite dev proxy / same-origin reverse proxy.
