// A static line chart of the share of high-risk files per month, for the
// printed report: fixed 0–100% axis (so changes aren't exaggerated), the
// High-risk threshold marked, no animation or hover. The numbers are also
// stated in the report's text, so the chart is described by its caption.
import { formatPercent } from "../dashboard/format.js";
import { RISK_LEVELS } from "../dashboard/riskLevels.js";
import { formatMonth } from "../dashboard/trendSummary.js";

const WIDTH = 640;
const HEIGHT = 180;
const PAD = { top: 10, right: 12, bottom: 26, left: 38 };
const Y_TICKS = [0, 0.25, 0.5, 0.75, 1];
const HIGH_MIN = RISK_LEVELS.find((level) => level.name === "high").min;

export default function ReportTrendChart({ points }) {
  const plotW = WIDTH - PAD.left - PAD.right;
  const plotH = HEIGHT - PAD.top - PAD.bottom;
  const x = (index) => PAD.left + (points.length === 1 ? plotW / 2 : (index / (points.length - 1)) * plotW);
  const y = (share) => PAD.top + (1 - share) * plotH;

  const line = points.map((point, index) => `${x(index).toFixed(1)},${y(point.highRiskShare).toFixed(1)}`).join(" ");
  const area = `${x(0)},${y(0)} ${line} ${x(points.length - 1)},${y(0)}`;

  // Label the first, middle and last months so labels never collide.
  const labelled = new Set([0, Math.floor((points.length - 1) / 2), points.length - 1]);

  return (
    <svg
      className="report-trend"
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      role="img"
      aria-label={`Share of high-risk files by month, from ${formatPercent(points[0].highRiskShare)} in ${formatMonth(
        points[0].periodEnd
      )} to ${formatPercent(points[points.length - 1].highRiskShare)} in ${formatMonth(
        points[points.length - 1].periodEnd
      )}`}
    >
      {Y_TICKS.map((tick) => (
        <g key={tick}>
          <line className="report-trend__grid" x1={PAD.left} x2={WIDTH - PAD.right} y1={y(tick)} y2={y(tick)} />
          <text className="report-trend__axis" x={PAD.left - 6} y={y(tick) + 4} textAnchor="end">
            {formatPercent(tick)}
          </text>
        </g>
      ))}

      {/* Above this line a month counts as High risk overall. */}
      <line
        className="report-trend__threshold"
        x1={PAD.left}
        x2={WIDTH - PAD.right}
        y1={y(HIGH_MIN)}
        y2={y(HIGH_MIN)}
      />
      <text className="report-trend__threshold-label" x={WIDTH - PAD.right} y={y(HIGH_MIN) - 4} textAnchor="end">
        High ({formatPercent(HIGH_MIN)}+)
      </text>

      <polygon className="report-trend__area" points={area} />
      <polyline className="report-trend__line" points={line} />
      {points.map((point, index) => (
        <circle key={point.periodEnd} className="report-trend__dot" cx={x(index)} cy={y(point.highRiskShare)} r="2.5" />
      ))}

      {points.map(
        (point, index) =>
          labelled.has(index) && (
            <text
              key={point.periodEnd}
              className="report-trend__axis"
              x={x(index)}
              y={HEIGHT - 6}
              textAnchor={index === 0 ? "start" : index === points.length - 1 ? "end" : "middle"}
            >
              {formatMonth(point.periodEnd)}
            </text>
          )
      )}
    </svg>
  );
}
