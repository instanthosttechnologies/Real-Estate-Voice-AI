import type { ReactNode } from "react";
import "./admin-workspace.css";

export default function AdminLayout({
  children,
}: {
  children: ReactNode;
}) {
  return (
    <div className="bm-admin-workspace">
      {children}
    </div>
  );
}
