"use client";

import { Mail, Video, FileText } from "lucide-react";

/**
 * Bottom bar with contact email and static demo links.
 */
export default function Footer() {
  const preventDemoNavigation = (e: React.MouseEvent<HTMLAnchorElement>) => {
    e.preventDefault();
  };

  return (
    <footer className="border-t border-slate-200 bg-white/95 text-slate-600">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4 flex flex-col sm:flex-row items-center justify-between gap-3 text-xs">
        <div className="flex items-center gap-2 text-slate-600">
          <Mail className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
          <span>Contact:</span>
          <a
            href="#contact-demo"
            onClick={preventDemoNavigation}
            aria-disabled="true"
            className="font-medium text-slate-800 hover:text-indigo-600 transition-colors cursor-default"
          >
            dev.sukhpreet87@gmail.com
          </a>
        </div>

        <nav className="flex flex-wrap items-center justify-center gap-5">
          <a
            href="#instagram-demo"
            onClick={preventDemoNavigation}
            aria-disabled="true"
            className="hover:text-indigo-600 transition-colors cursor-default"
          >
            Instagram
          </a>

          <a
            href="#x-demo"
            onClick={preventDemoNavigation}
            aria-disabled="true"
            className="hover:text-indigo-600 transition-colors cursor-default"
          >
            X
          </a>

          <a
            href="#terms-demo"
            onClick={preventDemoNavigation}
            aria-disabled="true"
            className="inline-flex items-center gap-1 hover:text-indigo-600 transition-colors cursor-default"
          >
            <FileText className="w-3.5 h-3.5" />
            <span>Terms &amp; Conditions</span>
          </a>

          <a
            href="#google-meet-demo"
            onClick={preventDemoNavigation}
            aria-disabled="true"
            className="inline-flex items-center gap-1 text-emerald-700 font-medium hover:text-emerald-800 transition-colors cursor-default"
          >
            <Video className="w-3.5 h-3.5" />
            <span>meet.google.com/demo-skillswap</span>
          </a>
        </nav>
      </div>
    </footer>
  );
}
