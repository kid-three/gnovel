import { useQuery } from '@tanstack/react-query';
import { useEffect, useState, type ReactNode } from 'react';
import { Link, Navigate, useParams } from 'react-router-dom';

import { api, unwrap } from '../api/client';
import { lastProjectId, rememberProject } from '../lastProject';

/** /bible: open the last project's story bible, or go pick a project. */
export function BibleRedirect() {
  const id = lastProjectId();
  return <Navigate to={id ? `/projects/${id}/bible` : '/'} replace />;
}

const LONG = 280; // Longer descriptions fold to a few lines with "Show more".

/** Text with the import's `[TODO: …]` gaps highlighted, so open questions stand out. */
function WithTodos({ text }: { text: string }) {
  const parts = text.split(/(\[TODO:[^\]]*\])/g);
  return (
    <>
      {parts.map((part, i) =>
        part.startsWith('[TODO:') ? (
          <mark key={i} className="rounded bg-amber-500/15 px-0.5 text-amber-300">
            {part}
          </mark>
        ) : (
          part
        ),
      )}
    </>
  );
}

function Entry({ name, description }: { name: string; description: string }) {
  const [open, setOpen] = useState(false);
  const long = description.length > LONG;
  return (
    <li className="rounded-xl border border-zinc-800 bg-zinc-800/40 p-4">
      <h3 className="font-semibold text-zinc-50">{name}</h3>
      {description ? (
        <p
          className={`mt-1 whitespace-pre-wrap text-sm text-zinc-300 ${long && !open ? 'line-clamp-4' : ''}`}
        >
          <WithTodos text={description} />
        </p>
      ) : (
        <p className="mt-1 text-sm text-zinc-500">No description yet.</p>
      )}
      {long && (
        <button
          type="button"
          onClick={() => setOpen(!open)}
          aria-expanded={open}
          className="mt-2 text-sm text-amber-400 hover:text-amber-300"
        >
          {open ? 'Show less' : 'Show more'}
        </button>
      )}
    </li>
  );
}

function Section({
  id,
  title,
  count,
  children,
}: {
  id: string;
  title: string;
  count: number;
  children: ReactNode;
}) {
  return (
    <section id={id} aria-label={title} className="scroll-mt-4 space-y-3">
      <h2 className="text-lg font-semibold">
        {title} <span className="text-sm font-normal text-zinc-500">{count}</span>
      </h2>
      {children}
    </section>
  );
}

const matches = (query: string, ...texts: string[]) =>
  !query || texts.some((text) => text.toLowerCase().includes(query));

export function BiblePage() {
  const projectId = Number(useParams().projectId);
  const [search, setSearch] = useState('');
  const projectParams = { params: { path: { project_id: projectId } } };

  const outline = useQuery({
    queryKey: ['outline', projectId],
    queryFn: async () => unwrap(await api.GET('/api/projects/{project_id}/outline', projectParams)),
    enabled: Number.isInteger(projectId),
  });
  const bible = useQuery({
    queryKey: ['story-bible', projectId],
    queryFn: async () =>
      unwrap(await api.GET('/api/projects/{project_id}/story-bible', projectParams)),
    enabled: Number.isInteger(projectId),
  });

  useEffect(() => {
    if (outline.isSuccess) rememberProject(projectId);
  }, [outline.isSuccess, projectId]);

  if (outline.isError || bible.isError)
    return (
      <p className="text-zinc-400">
        Project not found.{' '}
        <Link to="/" className="text-amber-400">
          Back to projects
        </Link>
      </p>
    );
  if (!bible.data) return <p className="text-zinc-500">Loading…</p>;

  const query = search.trim().toLowerCase();
  const characters = (bible.data.characters ?? []).filter((c) =>
    matches(query, c.name, c.description ?? ''),
  );
  const locations = (bible.data.locations ?? []).filter((l) =>
    matches(query, l.name, l.description ?? ''),
  );
  const rules = (bible.data.world_rules ?? []).filter((rule) => matches(query, rule));
  const style = bible.data.style_notes ?? '';
  const showStyle = !!style && matches(query, style);
  const empty =
    !bible.data.characters?.length &&
    !bible.data.locations?.length &&
    !bible.data.world_rules?.length &&
    !style;
  const nothingFound = !characters.length && !locations.length && !rules.length && !showStyle;

  const jumps = [
    { id: 'characters', label: 'Characters', count: characters.length },
    { id: 'places', label: 'Places', count: locations.length },
    { id: 'rules', label: 'World rules', count: rules.length },
    { id: 'style', label: 'Style', count: showStyle ? 1 : 0 },
  ];

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <header className="space-y-1">
        <Link to={`/projects/${projectId}`} className="text-sm text-zinc-400">
          ← {outline.data?.title ?? 'Project'}
        </Link>
        <h1 className="text-2xl font-semibold">Story bible</h1>
        <p className="text-sm text-zinc-500">
          Changes come in as proposals: brainstorm or import, then accept them.
        </p>
      </header>

      {empty ? (
        <p className="rounded-xl border border-zinc-800 p-4 text-sm text-zinc-400">
          Nothing here yet. Characters, places, world rules and style notes appear as you accept
          proposals in a{' '}
          <Link to={`/projects/${projectId}/session`} className="text-amber-400">
            brainstorm
          </Link>{' '}
          or import your notes.
        </p>
      ) : (
        <>
          <div className="sticky top-0 z-10 -mx-4 space-y-3 bg-zinc-900 px-4 py-2">
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search the bible"
              aria-label="Search the bible"
              className="w-full rounded-lg border border-zinc-700 bg-zinc-800 px-3 py-2 text-sm"
            />
            <nav aria-label="Bible sections" className="flex flex-wrap gap-2">
              {jumps.map((jump) => (
                <a
                  key={jump.id}
                  href={`#${jump.id}`}
                  onClick={(event) => {
                    // Scroll without changing the URL: the router owns it.
                    event.preventDefault();
                    document.getElementById(jump.id)?.scrollIntoView({ behavior: 'smooth' });
                  }}
                  className={`rounded-full border px-3 py-1 text-sm ${
                    jump.count
                      ? 'border-zinc-700 text-zinc-200 hover:border-zinc-500'
                      : 'pointer-events-none border-zinc-800 text-zinc-600'
                  }`}
                >
                  {jump.label} <span className="text-zinc-500">{jump.count}</span>
                </a>
              ))}
            </nav>
          </div>

          {nothingFound && <p className="text-sm text-zinc-500">Nothing matches “{search}”.</p>}

          {characters.length > 0 && (
            <Section id="characters" title="Characters" count={characters.length}>
              <ul className="space-y-3">
                {characters.map((c) => (
                  <Entry key={c.name} name={c.name} description={c.description ?? ''} />
                ))}
              </ul>
            </Section>
          )}
          {locations.length > 0 && (
            <Section id="places" title="Places" count={locations.length}>
              <ul className="space-y-3">
                {locations.map((l) => (
                  <Entry key={l.name} name={l.name} description={l.description ?? ''} />
                ))}
              </ul>
            </Section>
          )}
          {rules.length > 0 && (
            <Section id="rules" title="World rules" count={rules.length}>
              <ul className="space-y-2">
                {rules.map((rule, i) => (
                  <li
                    key={i}
                    className="whitespace-pre-wrap rounded-xl border border-zinc-800 bg-zinc-800/40 p-4 text-sm text-zinc-300"
                  >
                    <WithTodos text={rule} />
                  </li>
                ))}
              </ul>
            </Section>
          )}
          {showStyle && (
            <Section id="style" title="Style" count={1}>
              <p className="whitespace-pre-wrap rounded-xl border border-zinc-800 bg-zinc-800/40 p-4 text-sm text-zinc-300">
                <WithTodos text={style} />
              </p>
            </Section>
          )}
        </>
      )}
    </div>
  );
}
