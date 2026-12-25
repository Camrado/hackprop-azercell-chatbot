import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles/app.css"; // before Root: admin.css (imported there) overrides it
import { Root } from "./Root";

const root = document.getElementById("root");
if (root) createRoot(root).render(<StrictMode><Root /></StrictMode>);
