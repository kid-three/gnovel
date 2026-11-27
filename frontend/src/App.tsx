import { NavLink, Route, Routes, useLocation } from 'react-router-dom';

import { BackendStatus } from './components/BackendStatus';
import { OutlinePage, OutlineRedirect } from './pages/OutlinePage';
import { Placeholder } from './pages/Placeholder';
import { ProjectsPage } from './pages/ProjectsPage';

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
    path: '/voice',
    label: 'Voice',
    description: 'Talk through your story with push-to-talk or hands-free.',
  },
  {
    path: '/studio',
    label: 'Studio',
    description: 'Storyboard panels, compare versions and approve.',
  },
  {
    path: '/usage',
    label: 'Usage',
    description: 'Usage and costs per service, model and task.',
  },
] as const;

export default function App() {
  const { pathname } = useLocation();
  // A project page lives under /projects/:id but belongs to the Outline tab.
  const inProject = pathname.startsWith('/projects/');

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="flex items-center justify-between border-b border-zinc-800 px-4 py-3">
        <span className="font-semibold">Graphic Novel Studio</span>
        <BackendStatus />
      </header>

      <main className="flex-1 px-4 py-6">
        <Routes>
          <Route path="/" element={<ProjectsPage />} />
          <Route path="/outline" element={<OutlineRedirect />} />
          <Route path="/projects/:projectId" element={<OutlinePage />} />
          {views
            .filter((view) => view.path !== '/' && view.path !== '/outline')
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
              const active = isActive || (view.path === '/outline' && inProject);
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
