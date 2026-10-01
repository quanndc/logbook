import Charts
import SwiftUI

/// Donut chart of index doc-counts with a manual hover tooltip (Swift Charts'
/// built-in selection needs a tap/drag on macOS; plain mouse-hover needs this
/// geometry done by hand: convert the cursor position to an angle around the
/// pie's center, then find which cumulative slice that angle falls into).
struct PieChartWithHover: View {
    let indices: [ESIndexStat]
    let palette: [Color]

    @State private var hoveredID: String?

    private var total: Int { indices.reduce(0) { $0 + $1.count } }

    /// Cumulative (startFraction, endFraction) per slice, in the same top-start,
    /// clockwise order Swift Charts uses for SectorMark by default.
    private var slices: [(stat: ESIndexStat, start: Double, end: Double)] {
        var acc = 0.0
        return indices.map { stat in
            let frac = total > 0 ? Double(stat.count) / Double(total) : 0
            let s = acc
            acc += frac
            return (stat, s, acc)
        }
    }

    private func color(for index: Int) -> Color { palette[index % palette.count] }

    var body: some View {
        GeometryReader { geo in
            let side = min(geo.size.width, geo.size.height)
            ZStack {
                Chart(Array(indices.enumerated()), id: \.element.id) { i, stat in
                    SectorMark(angle: .value("Count", stat.count), innerRadius: .ratio(0.6), angularInset: 1.5)
                        .foregroundStyle(color(for: i))
                        .opacity(hoveredID == nil || hoveredID == stat.id ? 1 : 0.3)
                        .cornerRadius(3)
                }
                .chartLegend(.hidden)
                .padding(4)

                VStack(spacing: 2) {
                    if let hovered = indices.first(where: { $0.id == hoveredID }) {
                        Text(hovered.label).font(.system(size: 12, weight: .bold)).foregroundStyle(AppTheme.textPrimary)
                        Text(formatCount(hovered.count)).font(.system(size: 14, weight: .heavy, design: .rounded)).foregroundStyle(AppTheme.textPrimary)
                        Text(percentText(hovered)).font(.system(size: 10)).foregroundStyle(AppTheme.textTertiary)
                    } else {
                        Text("Total").font(.system(size: 11)).foregroundStyle(AppTheme.textTertiary)
                        Text(formatCount(total)).font(.system(size: 15, weight: .heavy, design: .rounded)).foregroundStyle(AppTheme.textPrimary)
                    }
                }
            }
            .frame(width: side, height: side, alignment: .center)
            .frame(width: geo.size.width, height: geo.size.height, alignment: .center)
            .contentShape(Rectangle())
            .onContinuousHover { phase in
                switch phase {
                case .active(let location):
                    hoveredID = slice(at: location, viewSize: geo.size, pieSide: side)
                case .ended:
                    hoveredID = nil
                }
            }
        }
    }

    private func slice(at point: CGPoint, viewSize: CGSize, pieSide: CGFloat) -> String? {
        let center = CGPoint(x: viewSize.width / 2, y: viewSize.height / 2)
        let dx = point.x - center.x
        let dy = point.y - center.y
        let radius = sqrt(dx * dx + dy * dy)
        let outer = pieSide / 2
        let inner = outer * 0.6
        guard radius >= inner, radius <= outer else { return nil }

        // atan2 gives angle from +x axis, counter-clockwise; SectorMark starts at
        // top (12 o'clock) and goes clockwise, so rotate by +90° and flip direction.
        var angle = atan2(dy, dx) + .pi / 2
        if angle < 0 { angle += 2 * .pi }
        let fraction = angle / (2 * .pi)

        return slices.first(where: { fraction >= $0.start && fraction < $0.end })?.stat.id
    }

    private func percentText(_ stat: ESIndexStat) -> String {
        guard total > 0 else { return "0%" }
        return String(format: "%.1f%%", Double(stat.count) / Double(total) * 100)
    }

    private func formatCount(_ n: Int) -> String {
        if n >= 1_000_000 { return String(format: "%.1fM", Double(n) / 1_000_000) }
        if n >= 1_000 { return String(format: "%.0fK", Double(n) / 1_000) }
        return "\(n)"
    }
}
