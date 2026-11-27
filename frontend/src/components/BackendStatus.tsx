import { useQuery } from '@tanstack/react-query';

import { api, unwrap } from '../api/client';

export function BackendStatus() {
  const { isPending, isError } = useQuery({
    queryKey: ['health'],
    queryFn: async () => unwrap(await api.GET('/health')),
    refetchInterval: 30_000,
    retry: false,
  });

  const [label, color] = isPending
    ? ['Connecting…', 'bg-zinc-500']
    : isError
      ? ['Backend offline', 'bg-red-500']
      : ['Backend online', 'bg-emerald-500'];

  return (
    <span className="inline-flex items-center gap-2 text-xs text-zinc-400" role="status">
      <span className={`h-2 w-2 rounded-full ${color}`} aria-hidden="true" />
      {label}
    </span>
  );
}
