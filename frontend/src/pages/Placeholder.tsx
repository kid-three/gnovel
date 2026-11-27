type Props = { title: string; description: string };

export function Placeholder({ title, description }: Props) {
  return (
    <section className="space-y-2">
      <h1 className="text-2xl font-semibold">{title}</h1>
      <p className="text-zinc-400">{description}</p>
    </section>
  );
}
