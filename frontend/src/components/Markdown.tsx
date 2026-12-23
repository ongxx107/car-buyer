import ReactMarkdown from "react-markdown";
import { safeHref } from "../lib/format";

/**
 * Renders assistant text. Model output is untrusted: react-markdown never emits raw
 * HTML, and only this small set of elements is allowed through.
 */
export function Markdown({ children }: { children: string }) {
  return (
    <div className="space-y-2 leading-relaxed [&_li]:ml-5 [&_ol]:list-decimal [&_ol]:space-y-1 [&_ul]:list-disc [&_ul]:space-y-1">
      <ReactMarkdown
        allowedElements={["p", "ul", "ol", "li", "strong", "em", "code", "a", "br"]}
        unwrapDisallowed
        components={{
          a: ({ href, children }) => (
            <a
              href={href ? safeHref(href) : undefined}
              target="_blank"
              rel="noopener noreferrer"
              className="text-accent underline underline-offset-2"
            >
              {children}
            </a>
          ),
          code: ({ children }) => (
            <code className="rounded bg-sunken px-1 py-0.5 text-[0.9em]">{children}</code>
          ),
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
