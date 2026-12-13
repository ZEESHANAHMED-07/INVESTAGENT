"use client";

import { useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/components/AuthProvider";

const NAV_ITEMS = [
  { href: "/", label: "Overview" },
  { href: "/research", label: "Research" },
  { href: "/documents", label: "Documents" },
  { href: "/history", label: "History" },
  { href: "/preferences", label: "Preferences" },
];

export default function SidebarLayout({ children }) {
  const pathname = usePathname();
  const { isAuthenticated, logout } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <div className="min-h-screen bg-[#090d16] text-slate-200 md:flex">
      {/* Mobile header */}
      <header className="flex items-center justify-between border-b border-slate-800 bg-slate-950/90 px-4 py-3 md:hidden">
        <Link href="/" className="flex items-center gap-2 font-semibold text-slate-100">
          <Image src="/logo.png" alt="InvestAgent logo" width={32} height={32} className="rounded-md" />
          InvestAgent
        </Link>
        <button
          type="button"
          onClick={() => setMobileOpen((v) => !v)}
          className="rounded-md border border-slate-700 px-2.5 py-1 text-xs text-slate-300"
        >
          {mobileOpen ? "Close" : "Menu"}
        </button>
      </header>

      {/* Sidebar */}
      <aside
        className={`${
          mobileOpen ? "block" : "hidden"
        } w-full border-b border-slate-800 bg-slate-950/80 md:flex md:w-60 md:shrink-0 md:flex-col md:justify-between md:border-r md:border-b-0`}
      >
        <div className="p-4">
          <Link href="/" className="hidden items-center gap-2.5 px-2 py-2 text-base font-semibold text-slate-100 md:flex">
            <Image src="/logo.png" alt="InvestAgent logo" width={32} height={32} className="rounded-md" />
            InvestAgent
          </Link>

          <nav className="mt-4 space-y-1">
            {NAV_ITEMS.map((item) => {
              const active = pathname === item.href;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setMobileOpen(false)}
                  className={`block rounded-lg px-3 py-2 text-sm font-medium transition ${
                    active
                      ? "bg-emerald-500/15 text-emerald-400"
                      : "text-slate-400 hover:bg-slate-900 hover:text-slate-200"
                  }`}
                >
                  {item.label}
                </Link>
              );
            })}
          </nav>
        </div>

        <div className="border-t border-slate-800 p-4 space-y-3">
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2 text-xs text-slate-400">
            Educational research only. Not financial advice.
          </div>
          {isAuthenticated ? (
            <button
              type="button"
              onClick={logout}
              className="w-full rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-300 transition hover:border-slate-500 hover:text-slate-100"
            >
              Sign Out
            </button>
          ) : (
            <div className="text-xs text-slate-500">Not signed in</div>
          )}
        </div>
      </aside>

      {/* Main content */}
      <main className="flex-1 px-4 py-6 md:px-8 md:py-8">
        <div className="mx-auto max-w-5xl">{children}</div>
      </main>
    </div>
  );
}
