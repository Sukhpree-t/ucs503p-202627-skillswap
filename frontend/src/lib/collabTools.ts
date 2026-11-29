export type CollabCategory =
  | "Notebooks"
  | "Code"
  | "Whiteboard"
  | "Design"
  | "Docs"
  | "Diagrams";

export interface CollabTool {
  id: string;
  name: string;
  category: CollabCategory;
  url: string;
  newFileUrl?: string;
  needsAccount: boolean;
  color?: string;
  iconName?: string;
}

export const COLLAB_TOOLS: CollabTool[] = [
  // Notebooks
  {
    id: "google-colab",
    name: "Google Colab",
    category: "Notebooks",
    url: "https://colab.research.google.com",
    newFileUrl: "https://colab.new",
    needsAccount: true,
    color: "#F9AB00",
    iconName: "SiGooglecolab",
  },
  {
    id: "kaggle",
    name: "Kaggle",
    category: "Notebooks",
    url: "https://www.kaggle.com",
    newFileUrl: "https://www.kaggle.com/code/new",
    needsAccount: true,
    color: "#20BEFF",
    iconName: "SiKaggle",
  },
  {
    id: "deepnote",
    name: "Deepnote",
    category: "Notebooks",
    url: "https://deepnote.com",
    needsAccount: true,
    color: "#3072F6",
    iconName: "SiDeepnote",
  },

  // Code
  {
    id: "github-codespaces",
    name: "GitHub Codespaces",
    category: "Code",
    url: "https://github.com/codespaces",
    newFileUrl: "https://github.com/codespaces/new",
    needsAccount: true,
    color: "#24292F",
    iconName: "SiGithub",
  },
  {
    id: "stackblitz",
    name: "StackBlitz",
    category: "Code",
    url: "https://stackblitz.com",
    needsAccount: false,
    color: "#1389FD",
    iconName: "SiStackblitz",
  },
  {
    id: "codesandbox",
    name: "CodeSandbox",
    category: "Code",
    url: "https://codesandbox.io",
    needsAccount: false,
    color: "#151515",
    iconName: "SiCodesandbox",
  },
  {
    id: "replit",
    name: "Replit",
    category: "Code",
    url: "https://replit.com",
    needsAccount: true,
    color: "#F26207",
    iconName: "SiReplit",
  },

  // Whiteboard
  {
    id: "figjam",
    name: "FigJam",
    category: "Whiteboard",
    url: "https://www.figma.com/figjam/",
    needsAccount: true,
    color: "#A259FF",
    iconName: "SiFigma",
  },
  {
    id: "excalidraw",
    name: "Excalidraw",
    category: "Whiteboard",
    url: "https://excalidraw.com",
    needsAccount: false,
    color: "#6965DB",
    iconName: "SiExcalidraw",
  },
  {
    id: "tldraw",
    name: "tldraw",
    category: "Whiteboard",
    url: "https://www.tldraw.com",
    needsAccount: false,
    color: "#232629",
    iconName: "SiTldraw",
  },
  {
    id: "miro",
    name: "Miro",
    category: "Whiteboard",
    url: "https://miro.com",
    needsAccount: true,
    color: "#FFD02F",
    iconName: "SiMiro",
  },

  // Design
  {
    id: "figma",
    name: "Figma",
    category: "Design",
    url: "https://www.figma.com",
    needsAccount: true,
    color: "#F24E1E",
    iconName: "SiFigma",
  },
  {
    id: "canva",
    name: "Canva",
    category: "Design",
    url: "https://www.canva.com",
    newFileUrl: "https://www.canva.com/design/new",
    needsAccount: true,
    color: "#00C4CC",
    iconName: "SiCanva",
  },

  // Docs
  {
    id: "google-docs",
    name: "Google Docs",
    category: "Docs",
    url: "https://docs.google.com",
    newFileUrl: "https://docs.new",
    needsAccount: true,
    color: "#4285F4",
    iconName: "SiGoogledocs",
  },
  {
    id: "google-sheets",
    name: "Google Sheets",
    category: "Docs",
    url: "https://sheets.google.com",
    newFileUrl: "https://sheets.new",
    needsAccount: true,
    color: "#0F9D58",
    iconName: "SiGooglesheets",
  },
  {
    id: "google-slides",
    name: "Google Slides",
    category: "Docs",
    url: "https://slides.google.com",
    newFileUrl: "https://slides.new",
    needsAccount: true,
    color: "#F4B400",
    iconName: "SiGoogleslides",
  },
  {
    id: "notion",
    name: "Notion",
    category: "Docs",
    url: "https://www.notion.so",
    needsAccount: true,
    color: "#000000",
    iconName: "SiNotion",
  },
  {
    id: "hackmd",
    name: "HackMD",
    category: "Docs",
    url: "https://hackmd.io",
    needsAccount: false,
    color: "#4A4A4A",
    iconName: "SiHackmd",
  },
  {
    id: "overleaf",
    name: "Overleaf",
    category: "Docs",
    url: "https://www.overleaf.com",
    needsAccount: true,
    color: "#47A141",
    iconName: "SiOverleaf",
  },

  // Diagrams
  {
    id: "diagrams-net",
    name: "diagrams.net",
    category: "Diagrams",
    url: "https://app.diagrams.net",
    needsAccount: false,
    color: "#F08705",
    iconName: "SiDiagramsdotnet",
  },
];
