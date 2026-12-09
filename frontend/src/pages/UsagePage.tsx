import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router-dom';

import { api, unwrap, type Schemas } from '../api/client';
import { formatCost } from '../toast';

type CostGroup = Schemas['CostGroup'];

const PERIODS = [
  { days: 7, label: '7 days' },
  { days: 30, label: '30 days' },
  { days: 90, label: '90 days' },
  { days: 0, label: 'All time' },
] as const;

const TASK_NAMES: Record<string, string> = {
  brainstorm: 'Text brainstorm',
  voice_brainstorm: 'Voice brainstorm',
  voice_transcription: 'Voice transcription',
  voice_reply: 'Reading replies aloud',
  image_prompt: 'Writing image prompts',
  image_edit_prompt: 'Writing edit instructions',
  panel_image: 'Panel images',
  chapter_review: 'Chapter reviews',
  import_notes: 'Importing writing',
  translation: 'Translation',
};

function Bars({
  title,
  groups,
  names,
}: {
  title: string;
  groups: CostGroup[];
  names?: Record<string, string>;
}) {
  const max = Math.max(...groups.map((g) => Number(g.cost_usd)), 0);
  return (
    <section aria-label={title} className="space-y-2">
      <h2 className="text-sm font-medium text-zinc-300">{title}</h2>
      {groups.length === 0 && <p className="text-sm text-zinc-500">Nothing yet.</p>}
      <ul className="space-y-1.5">
        {groups.map((group) => {
          const cost = Number(group.cost_usd);
          const label = names?.[group.key] ?? group.key;
          return (
            <li
              key={group.key}
              title={`${label}: ${formatCost(cost)} in ${group.calls} calls`}
              className="grid grid-cols-[minmax(0,9rem)_1fr_auto] items-center gap-2 text-xs"
            >
              <span className="truncate text-zinc-300">{label}</span>
              <span className="h-2 rounded-r bg-zinc-800">
                <span
                  className="block h-2 rounded-r bg-amber-400"
                  style={{ width: `${max ? Math.max((cost / max) * 100, 1) : 0}%` }}
                />
              </span>
              <span className="tabular-nums text-zinc-400">
                {formatCost(cost)} · {group.calls}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function Daily({ days }: { days: Schemas['DayCost'][] }) {
  const max = Math.max(...days.map((d) => Number(d.cost_usd)), 0);
  if (days.length === 0) return null;
  return (
    <section aria-label="Cost per day" className="space-y-2">
      <h2 className="text-sm font-medium text-zinc-300">Cost per day</h2>
      <div className="flex h-24 items-end gap-0.5 border-b border-zinc-700">
        {days.map((day) => {
          const cost = Number(day.cost_usd);
          return (
            <div
              key={day.day}
              title={`${day.day}: ${formatCost(cost)}`}
              className="group flex h-full min-w-1 flex-1 items-end hover:bg-zinc-800/60"
            >
              <span
                className="block w-full rounded-t-sm bg-amber-400 group-hover:bg-amber-300"
                style={{ height: `${max ? Math.max((cost / max) * 100, 2) : 0}%` }}
              />
            </div>
          );
        })}
      </div>
      <div className="flex justify-between text-[10px] text-zinc-500">
        <span>{days[0]?.day}</span>
        <span>{days.at(-1)?.day}</span>
      </div>
    </section>
  );
}

function amount(record: Schemas['UsageRecordRead']) {
  if (record.images) return `${record.images} image${record.images === 1 ? '' : 's'}`;
  if (record.audio_seconds) return `${Number(record.audio_seconds).toFixed(0)} s audio`;
  if (record.characters) return `${record.characters} chars`;
  if (record.input_tokens || record.output_tokens)
    return `${record.input_tokens ?? 0} in / ${record.output_tokens ?? 0} out tokens`;
  return '';
}

/** Deepgram reports no price per call: compare our records with Deepgram's own report. */
function DeepgramCheck({ days }: { days: number }) {
  const check = useQuery({
    queryKey: ['usage-deepgram', days],
    queryFn: async () =>
      unwrap(await api.GET('/api/usage/deepgram', { params: { query: { days: days || 366 } } })),
  });
  const data = check.data;
  if (!data) return null;
  const minutes = (value: string) => `${Number(value).toFixed(2)} min`;
  return (
    <section aria-label="Deepgram check" className="space-y-2">
      <h2 className="text-sm font-medium text-zinc-300">Deepgram check</h2>
      <table className="w-full text-left text-xs">
        <thead className="text-zinc-500">
          <tr>
            <th className="py-1 pr-2 font-normal" />
            <th className="py-1 pr-2 font-normal">Speech to text</th>
            <th className="py-1 pr-2 font-normal">Text to speech</th>
            <th className="py-1 text-right font-normal">Cost</th>
          </tr>
        </thead>
        <tbody className="text-zinc-300">
          <tr className="border-t border-zinc-800">
            <th className="py-1 pr-2 font-normal text-zinc-400">This app recorded</th>
            <td className="py-1 pr-2">{minutes(data.recorded.stt_minutes)}</td>
            <td className="py-1 pr-2">{data.recorded.tts_characters} chars</td>
            <td className="py-1 text-right tabular-nums">{formatCost(data.recorded.cost_usd)}</td>
          </tr>
          {data.reported && (
            <tr className="border-t border-zinc-800">
              <th className="py-1 pr-2 font-normal text-zinc-400">Deepgram counted</th>
              <td className="py-1 pr-2">{minutes(data.reported.stt_minutes)}</td>
              <td className="py-1 pr-2">{data.reported.tts_characters} chars</td>
              <td className="py-1 text-right tabular-nums">
                {data.billed_usd != null
                  ? `${formatCost(data.billed_usd)} billed`
                  : data.estimated_usd != null
                    ? `≈ ${formatCost(data.estimated_usd)}`
                    : ''}
              </td>
            </tr>
          )}
        </tbody>
      </table>
      <p className="text-xs text-zinc-500">
        {data.start} to {data.end} (UTC), whole Deepgram project. Prices used: $
        {data.stt_cost_per_minute}/min and ${data.tts_cost_per_1k_chars} per 1,000 chars.
        {data.reported && data.billed_usd == null && ' ≈ is Deepgram’s amounts at those prices.'}
      </p>
      {data.reported_error && <p className="text-xs text-red-400">{data.reported_error}</p>}
      {data.billed_error && <p className="text-xs text-zinc-500">{data.billed_error}</p>}
    </section>
  );
}

export function UsagePage() {
  const [days, setDays] = useState<number>(30);
  const [projectId, setProjectId] = useState<number | undefined>(undefined);

  const projects = useQuery({
    queryKey: ['projects'],
    queryFn: async () => unwrap(await api.GET('/api/projects')),
  });
  const usage = useQuery({
    queryKey: ['usage', days, projectId],
    queryFn: async () =>
      unwrap(await api.GET('/api/usage', { params: { query: { days, project_id: projectId } } })),
  });
  const data = usage.data;

  return (
    <section className="space-y-6">
      <h1 className="text-2xl font-semibold">Usage and costs</h1>

      <div className="flex flex-wrap items-center gap-2 text-sm">
        <div
          role="group"
          aria-label="Period"
          className="flex overflow-hidden rounded-lg border border-zinc-700"
        >
          {PERIODS.map((period) => (
            <button
              key={period.days}
              type="button"
              aria-pressed={days === period.days}
              onClick={() => setDays(period.days)}
              className={`px-3 py-1.5 ${days === period.days ? 'bg-zinc-700 text-zinc-100' : 'text-zinc-400'}`}
            >
              {period.label}
            </button>
          ))}
        </div>
        <select
          aria-label="Project"
          value={projectId ?? ''}
          onChange={(event) =>
            setProjectId(event.target.value ? Number(event.target.value) : undefined)
          }
          className="rounded-lg border border-zinc-700 bg-zinc-800 px-2 py-1.5"
        >
          <option value="">All projects</option>
          {projects.data?.map((project) => (
            <option key={project.id} value={project.id}>
              {project.title}
            </option>
          ))}
        </select>
      </div>

      {usage.isPending && <p className="text-zinc-400">Loading…</p>}
      {usage.isError && <p className="text-red-400">Could not load usage.</p>}
      {data && (
        <>
          <div>
            <p className="text-4xl font-semibold tabular-nums">{formatCost(data.total_usd)}</p>
            <p className="text-sm text-zinc-400">
              {data.calls} external calls {data.days ? `in the last ${data.days} days` : 'in total'}
            </p>
          </div>

          <Daily days={data.by_day} />
          <Bars title="By task" groups={data.by_task} names={TASK_NAMES} />
          <Bars title="By service" groups={data.by_service} />
          <Bars title="By model" groups={data.by_model} />
          <Bars title="By mode" groups={data.by_mode} />
          {projectId === undefined && <DeepgramCheck days={days} />}

          <section aria-label="Costliest sessions" className="space-y-2">
            <h2 className="text-sm font-medium text-zinc-300">Costliest sessions</h2>
            {data.top_sessions.length === 0 && (
              <p className="text-sm text-zinc-500">Nothing yet.</p>
            )}
            <ul className="space-y-1 text-sm">
              {data.top_sessions.map((s) => (
                <li key={s.session_id} className="flex justify-between gap-2">
                  <Link
                    to={`/projects/${s.project_id}/session?s=${s.session_id}`}
                    className="truncate text-amber-400"
                  >
                    {s.title}
                  </Link>
                  <span className="shrink-0 tabular-nums text-zinc-400">
                    {formatCost(s.cost_usd)}
                  </span>
                </li>
              ))}
            </ul>
          </section>

          <section aria-label="Recent calls" className="space-y-2">
            <h2 className="text-sm font-medium text-zinc-300">Recent calls</h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="text-zinc-500">
                  <tr>
                    <th className="py-1 pr-2 font-normal">When</th>
                    <th className="py-1 pr-2 font-normal">Task</th>
                    <th className="py-1 pr-2 font-normal">Model</th>
                    <th className="py-1 pr-2 font-normal">Amount</th>
                    <th className="py-1 text-right font-normal">Cost</th>
                  </tr>
                </thead>
                <tbody className="text-zinc-300">
                  {data.recent.map((r) => (
                    <tr key={r.id} className="border-t border-zinc-800">
                      <td className="whitespace-nowrap py-1 pr-2">
                        {new Date(r.created_at).toLocaleString([], {
                          month: 'short',
                          day: 'numeric',
                          hour: '2-digit',
                          minute: '2-digit',
                        })}
                      </td>
                      <td className="py-1 pr-2">
                        {TASK_NAMES[r.task ?? ''] ?? r.task ?? r.service}
                      </td>
                      <td className="break-all py-1 pr-2 text-zinc-400">{r.model}</td>
                      <td className="py-1 pr-2 text-zinc-400">{amount(r)}</td>
                      <td className="py-1 text-right tabular-nums">{formatCost(r.cost_usd)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <p className="text-xs text-zinc-500">
            OpenRouter reports the exact cost of each call, images included. Deepgram costs are computed
            from the prices in the backend .env; the Deepgram check compares them with
            Deepgram&rsquo;s own count.
          </p>
        </>
      )}
    </section>
  );
}
