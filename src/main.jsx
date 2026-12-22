import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App.jsx";
import "./index.css";

// Descarta cópias antigas de credenciais locais. A sessão agora é do Flask.
for (const key of ["leiasj_users_v1", "leiasj_logged_user"]) {
  localStorage.removeItem(key);
}

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </React.StrictMode>
);
