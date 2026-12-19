import Icon from "./Icon";

export type Theme = "light" | "dark";

interface Props {
  theme: Theme;
  onToggle: () => void;
  compact?: boolean;
}

export default function ThemeToggle({ theme, onToggle, compact = false }: Props) {
  const isDark = theme === "dark";
  const label = isDark ? "切换到白天模式" : "切换到黑夜模式";
  return (
    <button className={`liquid theme-toggle ${compact ? "icon-button" : ""}`}
      type="button" onClick={onToggle} aria-label={label} aria-pressed={isDark} title={label}>
      <span key={theme} className="theme-icon"><Icon name={isDark ? "sun" : "moon"} /></span>
      {!compact && <span>{isDark ? "浅色模式" : "深色模式"}</span>}
    </button>
  );
}
