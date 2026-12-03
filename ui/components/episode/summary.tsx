import Markdown, { type Components } from 'react-markdown';

// react-markdown does not render raw HTML unless a plugin enables it: the
// summary comes from a model and is shown as Markdown only.
const components: Components = {
  h1: ({ children }) => (
    <h3 className="mt-5 mb-2 text-base font-semibold">{children}</h3>
  ),
  h2: ({ children }) => (
    <h3 className="mt-5 mb-2 text-base font-semibold">{children}</h3>
  ),
  h3: ({ children }) => (
    <h4 className="mt-4 mb-1.5 text-[15px] font-semibold">{children}</h4>
  ),
  p: ({ children }) => <p className="my-2.5">{children}</p>,
  ul: ({ children }) => (
    <ul className="my-2.5 list-disc space-y-1 pl-5">{children}</ul>
  ),
  ol: ({ children }) => (
    <ol className="my-2.5 list-decimal space-y-1 pl-5">{children}</ol>
  ),
  blockquote: ({ children }) => (
    <blockquote className="my-3 border-l-2 border-brand pl-4 text-muted-foreground">
      {children}
    </blockquote>
  ),
  a: ({ children, href }) => (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer nofollow"
      className="text-brand underline underline-offset-2"
    >
      {children}
    </a>
  ),
  // A summary has no reason to load remote images.
  img: () => null,
};

export function Summary({ markdown }: { markdown: string }) {
  return (
    <div
      data-testid="summary"
      className="text-[15px] leading-relaxed first:[&>*]:mt-0"
    >
      <Markdown components={components}>{markdown}</Markdown>
    </div>
  );
}
