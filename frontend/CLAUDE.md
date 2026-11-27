# Frontend (React PWA)

- React 18+, Vite, TypeScript strict, Tailwind, TanStack Query, React Router.
- PWA via vite-plugin-pwa; must work well on a phone screen first.
- Main views: Projects, Story Outline (chapter/scene/panel tree), Voice Session,
  Storyboard Studio (panel versions, approve), Usage and Costs (menu item).
- Voice: capture mic with MediaRecorder or AudioWorklet, stream to backend /ws/voice.
  Big push-to-talk button plus a hands-free toggle.
- Show a short cost toast when a task finishes (session, review, approved panel).
- Talk only to our backend API. Generate API types from the FastAPI OpenAPI schema.
- Lint with ESLint, format with Prettier, test with Vitest.
