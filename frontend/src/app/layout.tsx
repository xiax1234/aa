import type { Metadata } from "next";
import "./globals.css";
import ClientLayout from "@/components/ClientLayout";

export const metadata: Metadata = {
  title: "MarsAgent - 智能数据分析平台",
  description: "企业级多智能体数据分析平台",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <head>
        <script
          dangerouslySetInnerHTML={{
            __html: `
              try {
                const t = localStorage.getItem('marsagent-theme');
                const d = t === 'dark' || (!t && window.matchMedia('(prefers-color-scheme: dark)').matches);
                if (d) document.documentElement.classList.add('dark');
              } catch(e) {}
            `,
          }}
        />
      </head>
      <body className="bg-[var(--bg)] text-[var(--text-primary)] transition-colors">
        <ClientLayout>{children}</ClientLayout>
        {/* 全局悬浮聊天气泡：仅顶层窗口加载，iframe 嵌入时不重复显示 */}
        <script
          dangerouslySetInnerHTML={{
            __html: `
              (function(){
                if (window.self !== window.top) return;
                var s = document.createElement('script');
                s.src = window.location.origin + '/embed.js';
                var m = /instance_id=([^&]+)/.exec(window.location.search);
                if (m) s.setAttribute('data-instance-id', decodeURIComponent(m[1]));
                document.body.appendChild(s);
              })();
            `,
          }}
        />
      </body>
    </html>
  );
}
