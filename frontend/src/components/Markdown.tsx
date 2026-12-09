import ReactMarkdown, { type Components } from 'react-markdown';

/*
 * Assistant replies come as Markdown (lists, bold, the odd heading). Rendered here with the
 * chat's own styles. react-markdown never renders raw HTML, so model output stays text.
 */

const components: Components = {
  p: ({ children }) => <p className="my-2 first:mt-0 last:mb-0">{children}</p>,
  ul: ({ children }) => <ul className="my-2 list-disc space-y-1 pl-5">{children}</ul>,
  ol: ({ children }) => <ol className="my-2 list-decimal space-y-1 pl-5">{children}</ol>,
  li: ({ children }) => <li className="pl-0.5">{children}</li>,
  strong: ({ children }) => <strong className="font-semibold text-zinc-50">{children}</strong>,
  h1: ({ children }) => <p className="mt-3 mb-1 font-semibold text-zinc-50">{children}</p>,
  h2: ({ children }) => <p className="mt-3 mb-1 font-semibold text-zinc-50">{children}</p>,
  h3: ({ children }) => <p className="mt-3 mb-1 font-semibold text-zinc-50">{children}</p>,
  code: ({ children }) => <code className="rounded bg-zinc-900 px-1 text-[0.9em]">{children}</code>,
  pre: ({ children }) => (
    <pre className="my-2 overflow-x-auto rounded-lg bg-zinc-900 p-2 text-xs">{children}</pre>
  ),
  blockquote: ({ children }) => (
    <blockquote className="my-2 border-l-2 border-zinc-600 pl-3 text-zinc-300">
      {children}
    </blockquote>
  ),
  a: ({ children, href }) => (
    <a href={href} target="_blank" rel="noreferrer" className="text-amber-400 underline">
      {children}
    </a>
  ),
};

export function Markdown({ text }: { text: string }) {
  return <ReactMarkdown components={components}>{text}</ReactMarkdown>;
}
