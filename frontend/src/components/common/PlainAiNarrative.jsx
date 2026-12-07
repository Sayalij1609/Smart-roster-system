/**
 * Render AI narratives cleanly into scannable plain-English lines, section headings,
 * and bullet points instead of one flat unformatted paragraph.
 */
function PlainAiNarrative({ text, className = '' }) {
  if (!text || !String(text).trim()) {
    return null;
  }

  const lines = String(text)
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);

  return (
    <div className={`space-y-1.5 text-xs leading-relaxed ${className}`}>
      {lines.map((line, index) => {
        const cleanLine = line.replace(/\*\*/g, '');
        const isBullet = /^[-*•]\s+/.test(cleanLine) || /^\d+\.\s+/.test(cleanLine);

        if (isBullet) {
          const itemText = cleanLine.replace(/^([-*•]|\d+\.)\s+/, '');
          return (
            <div key={`${index}-${cleanLine.slice(0, 20)}`} className="flex items-start gap-2 pl-1">
              <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-500" />
              <span className="text-slate-800">{itemText}</span>
            </div>
          );
        }

        const labelMatch = cleanLine.match(/^([A-Za-z][A-Za-z\s/-]{2,32}):\s*(.*)$/);
        if (labelMatch) {
          const [, heading, body] = labelMatch;
          return (
            <div key={`${index}-${heading}`} className="pt-0.5">
              <span className="font-bold text-indigo-950">{heading}:</span>{' '}
              {body ? <span className="text-slate-800">{body}</span> : null}
            </div>
          );
        }

        return (
          <p key={`${index}-${cleanLine.slice(0, 20)}`} className="text-slate-800">
            {cleanLine}
          </p>
        );
      })}
    </div>
  );
}

export default PlainAiNarrative;
