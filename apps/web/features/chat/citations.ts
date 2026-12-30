/** Finds [S1] in an answer. The server has already removed labels that aren't real sources. */
const LABEL = /\[(S\d{1,3})\]/g;

/** Sources are numbered in the order an answer first mentions them: 1, 2, 3. */
export function numberSources(text: string): Map<string, number> {
  const numbers = new Map<string, number>();
  for (const [, label] of text.matchAll(LABEL)) {
    if (!numbers.has(label)) numbers.set(label, numbers.size + 1);
  }
  return numbers;
}

type Node = { type: string; value?: string; children?: Node[]; data?: unknown };

/** Markdown plugin: turns [S1] into a <cite> element. Code is left alone. */
export function citationPlugin() {
  return (tree: unknown) => visit(tree as Node);
}

function visit(node: Node) {
  node.children = node.children?.flatMap((child) => {
    if (child.type !== "text" || !child.value) {
      visit(child);
      return [child];
    }
    // Splitting on a pattern with a group gives text, label, text, label, text.
    return child.value.split(LABEL).flatMap((part, index): Node[] => {
      if (index % 2 === 0) return part ? [{ type: "text", value: part }] : [];
      return [
        {
          type: "citation",
          data: { hName: "cite", hProperties: { title: part } },
          children: [{ type: "text", value: part }],
        },
      ];
    });
  });
}

export function pageText(start?: number | null, end?: number | null): string {
  if (!start) return "";
  return !end || end === start ? `page ${start}` : `pages ${start}–${end}`;
}
