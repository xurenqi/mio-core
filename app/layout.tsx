import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Mio Core 控制中心",
  description: "个人云服务器的私人状态与命令控制中心。",
  icons: {
    icon: "/favicon.svg",
    shortcut: "/favicon.svg",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN">
      <body className="antialiased bg-slate-50 text-slate-900">{children}</body>
    </html>
  );
}
