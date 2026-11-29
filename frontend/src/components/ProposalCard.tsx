import type { Proposal } from '../api/client';
import { describeOperation, operationDetails, type outlineNames } from '../proposals';

type Props = {
  proposal: Proposal;
  names: ReturnType<typeof outlineNames>;
  busy: boolean;
  onAccept: () => void;
  onReject: () => void;
};

const statusStyle = {
  pending: 'border-amber-500/60',
  accepted: 'border-emerald-600/60',
  rejected: 'border-zinc-700 opacity-60',
} as const;

export function ProposalCard({ proposal, names, busy, onAccept, onReject }: Props) {
  return (
    <article
      aria-label={`Proposal: ${proposal.summary}`}
      className={`space-y-2 rounded-xl border bg-zinc-900 p-3 ${statusStyle[proposal.status]}`}
    >
      <header className="flex items-start justify-between gap-2">
        <h3 className="text-sm font-medium">{proposal.summary}</h3>
        {proposal.status !== 'pending' && (
          <span
            className={`shrink-0 text-xs ${proposal.status === 'accepted' ? 'text-emerald-400' : 'text-zinc-500'}`}
          >
            {proposal.status === 'accepted' ? 'Accepted' : 'Rejected'}
          </span>
        )}
      </header>
      <ul className="space-y-1 text-sm text-zinc-300">
        {proposal.operations.map((op, i) => (
          <li key={i}>
            {describeOperation(op, names)}
            {operationDetails(op).map((line, j) => (
              <span key={j} className="block pl-3 text-xs text-zinc-500">
                {line}
              </span>
            ))}
          </li>
        ))}
      </ul>
      {proposal.status === 'pending' && (
        <div className="flex gap-2 pt-1">
          <button
            type="button"
            onClick={onAccept}
            disabled={busy}
            className="flex-1 rounded-lg bg-amber-500 py-2 text-sm font-medium text-zinc-900 disabled:opacity-40"
          >
            Accept
          </button>
          <button
            type="button"
            onClick={onReject}
            disabled={busy}
            className="flex-1 rounded-lg border border-zinc-700 py-2 text-sm disabled:opacity-40"
          >
            Reject
          </button>
        </div>
      )}
    </article>
  );
}
