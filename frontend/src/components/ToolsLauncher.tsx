"use client";

import React, { useState } from "react";
import { COLLAB_TOOLS, CollabCategory, CollabTool } from "@/lib/collabTools";
import { ExternalLink, Sparkles, UserCheck, ShieldCheck } from "lucide-react";
import {
  SiGooglecolab,
  SiKaggle,
  SiDeepnote,
  SiGithub,
  SiStackblitz,
  SiCodesandbox,
  SiReplit,
  SiFigma,
  SiExcalidraw,
  SiTldraw,
  SiMiro,
  SiGoogledocs,
  SiGooglesheets,
  SiGoogleslides,
  SiNotion,
  SiHackmd,
  SiOverleaf,
  SiDiagramsdotnet,
} from "react-icons/si";

const ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  SiGooglecolab,
  SiKaggle,
  SiDeepnote,
  SiGithub,
  SiStackblitz,
  SiCodesandbox,
  SiReplit,
  SiFigma,
  SiExcalidraw,
  SiTldraw,
  SiMiro,
  SiGoogledocs,
  SiGooglesheets,
  SiGoogleslides,
  SiNotion,
  SiHackmd,
  SiOverleaf,
  SiDiagramsdotnet,
};

const CATEGORIES: Array<"All" | CollabCategory> = [
  "All",
  "Notebooks",
  "Code",
  "Whiteboard",
  "Design",
  "Docs",
  "Diagrams",
];

interface ToolsLauncherProps {
  variant?: "grid" | "compact";
  className?: string;
}

export default function ToolsLauncher({
  variant = "grid",
  className = "",
}: ToolsLauncherProps) {
  const [selectedCategory, setSelectedCategory] = useState<"All" | CollabCategory>("All");

  const filteredTools = COLLAB_TOOLS.filter(
    (t) => selectedCategory === "All" || t.category === selectedCategory
  );

  return (
    <div className={`space-y-4 ${className}`}>
      {/* Category Filter Chips */}
      <div
        className="flex items-center gap-1.5 overflow-x-auto pb-1 scrollbar-none"
        role="tablist"
        aria-label="Filter collaboration tools by category"
      >
        {CATEGORIES.map((cat) => {
          const active = selectedCategory === cat;
          return (
            <button
              key={cat}
              role="tab"
              aria-selected={active}
              onClick={() => setSelectedCategory(cat)}
              className={`text-xs px-3 py-1.5 rounded-full font-medium transition-all shrink-0 focus:outline-none focus:ring-2 focus:ring-indigo-500 ${
                active
                  ? "bg-indigo-600 text-white shadow-sm"
                  : "bg-slate-800/80 text-slate-300 hover:bg-slate-700/80 border border-slate-700/60"
              }`}
            >
              {cat}
            </button>
          );
        })}
      </div>

      {/* Tools Listing */}
      {variant === "grid" ? (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-3">
          {filteredTools.map((tool) => {
            const launchUrl = tool.newFileUrl || tool.url;
            const Icon = tool.iconName ? ICONS[tool.iconName] : null;

            return (
              <a
                key={tool.id}
                href={launchUrl}
                target="_blank"
                rel="noopener noreferrer"
                aria-label={`Open ${tool.name} in a new tab`}
                className="group relative flex flex-col justify-between p-3.5 rounded-2xl bg-slate-900/90 border border-slate-800 hover:border-indigo-500/50 hover:bg-slate-850 hover:shadow-lg hover:shadow-indigo-500/10 transition-all focus:outline-none focus:ring-2 focus:ring-indigo-500"
              >
                <div>
                  <div className="flex items-start justify-between gap-2 mb-2.5">
                    {/* Logo Tile / Fallback Letter */}
                    <div
                      className="w-10 h-10 rounded-xl flex items-center justify-center text-white shadow-inner shrink-0"
                      style={{ backgroundColor: tool.color || "#4F46E5" }}
                    >
                      {Icon ? (
                        <Icon className="w-5 h-5 text-white" />
                      ) : (
                        <span className="font-bold text-base tracking-wider uppercase">
                          {tool.name.charAt(0)}
                        </span>
                      )}
                    </div>

                    <ExternalLink className="w-4 h-4 text-slate-500 group-hover:text-indigo-400 group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-all" />
                  </div>

                  <h4 className="text-sm font-semibold text-slate-100 group-hover:text-white truncate">
                    {tool.name}
                  </h4>
                  <p className="text-[11px] text-slate-400 mt-0.5">{tool.category}</p>
                </div>

                <div className="mt-3 pt-2.5 border-t border-slate-800/80 flex items-center justify-between text-[10px]">
                  {tool.needsAccount ? (
                    <span className="inline-flex items-center gap-1 text-slate-400">
                      <UserCheck className="w-3 h-3 text-amber-400/80" />
                      Needs account
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-emerald-400 font-medium">
                      <ShieldCheck className="w-3 h-3" />
                      No account needed
                    </span>
                  )}

                  {tool.newFileUrl && (
                    <span className="text-indigo-400/90 font-medium flex items-center gap-0.5">
                      <Sparkles className="w-2.5 h-2.5" />
                      .new
                    </span>
                  )}
                </div>
              </a>
            );
          })}
        </div>
      ) : (
        /* Compact variant for cards */
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2.5">
          {filteredTools.map((tool) => {
            const launchUrl = tool.newFileUrl || tool.url;
            const Icon = tool.iconName ? ICONS[tool.iconName] : null;

            return (
              <a
                key={tool.id}
                href={launchUrl}
                target="_blank"
                rel="noopener noreferrer"
                aria-label={`Open ${tool.name} in a new tab`}
                className="group flex items-center gap-2.5 p-2 rounded-xl bg-slate-800/70 border border-slate-700/60 hover:border-indigo-500/50 hover:bg-slate-800 transition-all focus:outline-none focus:ring-2 focus:ring-indigo-500"
              >
                {/* Logo Tile / Letter Fallback */}
                <div
                  className="w-7 h-7 rounded-lg flex items-center justify-center text-white shrink-0"
                  style={{ backgroundColor: tool.color || "#4F46E5" }}
                >
                  {Icon ? (
                    <Icon className="w-4 h-4 text-white" />
                  ) : (
                    <span className="font-bold text-xs uppercase">{tool.name.charAt(0)}</span>
                  )}
                </div>

                <div className="min-w-0 flex-1">
                  <p className="text-xs font-medium text-slate-200 group-hover:text-white truncate">
                    {tool.name}
                  </p>
                  <p className="text-[10px] text-slate-400 truncate">
                    {tool.needsAccount ? "Account" : "Instant"}
                  </p>
                </div>

                <ExternalLink className="w-3 h-3 text-slate-500 group-hover:text-indigo-400 shrink-0 mr-1" />
              </a>
            );
          })}
        </div>
      )}

      {/* Footer attribution note */}
      <p className="text-[11px] text-slate-500 text-center pt-2">
        Logos belong to their respective owners; SkillSwap is not affiliated with these tools.
      </p>
    </div>
  );
}
