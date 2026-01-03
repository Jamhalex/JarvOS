import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import StatusPage from "./components/StatusPage.jsx";
import "./styles.css";

const root = document.getElementById("root");
const path = typeof window !== "undefined" ? window.location.pathname : "/";
const isStatusRoute = path === "/" || path === "/status";

createRoot(root).render(isStatusRoute ? <StatusPage /> : <App />);
