import SwiftUI

enum AppTab: String, CaseIterable, Identifiable {
    case chat = "Overview"
    case debug = "Debug"
    case esData = "ES Data"
    var id: String { rawValue }

    var icon: String {
        switch self {
        case .chat: return "bubble.left.and.bubble.right"
        case .debug: return "ladybug"
        case .esData: return "cylinder.split.1x2"
        }
    }

    var eyebrow: String {
        switch self {
        case .chat: return "Chat with the agent"
        case .debug: return "Question sets, import, batch runs, history"
        case .esData: return "Real dataset in Elasticsearch"
        }
    }
}

struct AppSidebar: View {
    @Binding var selectedTab: AppTab
    let backendOnline: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 8) {
                Text("INSIDER")
                    .font(.system(size: 17, weight: .heavy))
                    .foregroundStyle(AppTheme.textPrimary)
                Text("local")
                    .font(.system(size: 9, weight: .bold))
                    .padding(.horizontal, 7).padding(.vertical, 3)
                    .background(AppTheme.accentGreen.opacity(0.18), in: Capsule())
                    .foregroundStyle(AppTheme.accentGreen)
            }
            .padding(.bottom, 28)

            Text("MAIN")
                .font(.system(size: 10, weight: .bold))
                .foregroundStyle(AppTheme.textTertiary)
                .padding(.bottom, 8)

            VStack(spacing: 3) {
                ForEach(AppTab.allCases) { tab in
                    navItem(tab)
                }
            }

            Spacer()

            VStack(alignment: .leading, spacing: 10) {
                HStack(spacing: 6) {
                    StatusDot(kind: backendOnline ? .good : .bad)
                    Text(backendOnline ? "Backend is running" : "Backend disconnected")
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundStyle(AppTheme.textPrimary)
                }
                Text("qwen3.5:9b · Ollama local · Elasticsearch :9200")
                    .font(.system(size: 10))
                    .foregroundStyle(AppTheme.textTertiary)
            }
            .padding(14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .cardStyle(radius: 14)
        }
        .padding(18)
        .frame(width: 220)
        .frame(maxHeight: .infinity, alignment: .top)
        .background(AppTheme.sidebarBackground)
    }

    private func navItem(_ tab: AppTab) -> some View {
        let selected = tab == selectedTab
        return Button {
            selectedTab = tab
        } label: {
            HStack(spacing: 10) {
                Image(systemName: tab.icon)
                    .font(.system(size: 13, weight: .medium))
                    .frame(width: 18)
                Text(tab.rawValue)
                    .font(.system(size: 13, weight: selected ? .semibold : .regular))
                Spacer()
            }
            .foregroundStyle(selected ? AppTheme.accentGreen : AppTheme.textSecondary)
            .padding(.horizontal, 10)
            .padding(.vertical, 8)
            .background(
                selected ? AppTheme.accentGreen.opacity(0.14) : Color.clear,
                in: RoundedRectangle(cornerRadius: 10)
            )
        }
        .buttonStyle(.plain)
    }
}

struct AppTopBar: View {
    let eyebrow: String
    let title: String
    @Binding var autoRun: Bool

    var body: some View {
        HStack(alignment: .center) {
            VStack(alignment: .leading, spacing: 2) {
                Text(eyebrow)
                    .font(.system(size: 11))
                    .foregroundStyle(AppTheme.textTertiary)
                Text(title)
                    .font(.system(size: 26, weight: .bold))
                    .foregroundStyle(AppTheme.textPrimary)
            }
            Spacer()
            PillToggle(title: "Auto-run", subtitle: "Automatically run the list in sequence", isOn: $autoRun)

            HStack(spacing: 8) {
                Circle()
                    .fill(LinearGradient(colors: [AppTheme.accentBlue, AppTheme.accentPurple], startPoint: .topLeading, endPoint: .bottomTrailing))
                    .frame(width: 34, height: 34)
                    .overlay(Image(systemName: "cpu").font(.system(size: 13)).foregroundStyle(.white))
                VStack(alignment: .leading, spacing: 0) {
                    Text("qwen3.5:9b").font(.system(size: 11, weight: .semibold)).foregroundStyle(AppTheme.textPrimary)
                    Text("Ollama · local").font(.system(size: 9)).foregroundStyle(AppTheme.textTertiary)
                }
            }
            .padding(.leading, 4)
        }
        .padding(.horizontal, 28)
        .padding(.top, 24)
        .padding(.bottom, 18)
    }
}
