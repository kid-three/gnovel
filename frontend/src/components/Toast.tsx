/** A short message at the bottom of the screen, e.g. what a finished task cost. */
export function Toast({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div
      role="status"
      className="fixed inset-x-0 bottom-[calc(4rem+env(safe-area-inset-bottom))] z-20 mx-auto w-fit max-w-[90%] rounded-full bg-zinc-100 px-4 py-2 text-sm text-zinc-900 shadow-lg"
    >
      {message}
    </div>
  );
}
