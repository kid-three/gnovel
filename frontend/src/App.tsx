import { Link, NavLink, Route, Routes, useLocation } from 'react-router-dom';

import { BackendStatus } from './components/BackendStatus';
import { BiblePage, BibleRedirect } from './pages/BiblePage';
import { OutlinePage, OutlineRedirect } from './pages/OutlinePage';
import { ModelsPage } from './pages/ModelsPage';
import { Placeholder } from './pages/Placeholder';
import { ProjectsPage } from './pages/ProjectsPage';
import { SessionPage, SessionRedirect } from './pages/SessionPage';
import { StudioPage, StudioRedirect } from './pages/StudioPage';
import { UsagePage } from './pages/UsagePage';

const views = [
  {
    path: '/',
    label: 'Projects',
    description: 'Your graphic novel projects will appear here.',
  },
  {
    path: '/outline',
    label: 'Outline',
    description: 'Chapter, scene and panel tree.',
  },
  {
    path: '/bible',
    label: 'Bible',
    description: 'Characters, places, world rules and style notes.',
  },
  {
    path: '/session',
    label: 'Session',
    description: 'Brainstorm your story by text (voice comes next).',
  },
  {
    path: '/studio',
    label: 'Studio',
    description: 'Storyboard panels, compare versions and approve.',
  },
] as const;

export default function App() {
  const { pathname } = useLocation();
  // Project pages live under /projects/:id but belong to the Outline and Session tabs.
  const projectTab = /^\/projects\/\d+\/session/.test(pathname)
    ? '/session'
    : /^\/projects\/\d+\/bible/.test(pathname)
      ? '/bible'
      : /^\/projects\/\d+\/studio/.test(pathname)
        ? '/studio'
        : pathname.startsWith('/projects/')
          ? '/outline'
          : null;

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="flex items-center justify-between border-b border-zinc-800 px-4 py-3">
        <span className="font-semibold">Graphic Novel Studio</span>
        <div className="flex items-center gap-4">
          <BackendStatus />
          <Link to="/usage" className="text-sm text-zinc-400 hover:text-zinc-200">
            Usage
          </Link>
          <Link to="/models" className="text-sm text-zinc-400 hover:text-zinc-200">
            Models
          </Link>
        </div>
      </header>

      <main className="flex-1 px-4 py-6">
        <Routes>
          <Route path="/" element={<ProjectsPage />} />
          <Route path="/outline" element={<OutlineRedirect />} />
          <Route path="/projects/:projectId" element={<OutlinePage />} />
          <Route path="/bible" element={<BibleRedirect />} />
          <Route path="/projects/:projectId/bible" element={<BiblePage />} />
          <Route path="/session" element={<SessionRedirect />} />
          <Route path="/projects/:projectId/session" element={<SessionPage />} />
          <Route path="/studio" element={<StudioRedirect />} />
          <Route path="/projects/:projectId/studio" element={<StudioPage />} />
          <Route path="/models" element={<ModelsPage />} />
          <Route path="/usage" element={<UsagePage />} />
          {views
            .filter(
              (view) => !['/', '/outline', '/bible', '/session', '/studio'].includes(view.path),
            )
            .map((view) => (
              <Route
                key={view.path}
                path={view.path}
                element={<Placeholder title={view.label} description={view.description} />}
              />
            ))}
          <Route path="*" element={<Placeholder title="Not found" description="No such page." />} />
        </Routes>
      </main>

      {/* Bottom tab bar: phone first. */}
      <nav className="sticky bottom-0 grid grid-cols-5 border-t border-zinc-800 bg-zinc-900 pb-[env(safe-area-inset-bottom)]">
        {views.map((view) => (
          <NavLink
            key={view.path}
            to={view.path}
            end
            className={({ isActive }) => {
              const active = isActive || view.path === projectTab;
              return `py-3 text-center text-sm ${active ? 'text-amber-400' : 'text-zinc-400'}`;
            }}
          >
            {view.label}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
