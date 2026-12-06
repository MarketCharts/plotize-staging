"use client";

import Link from "next/link";
import {usePathname} from "next/navigation";
import {useEffect, useRef} from "react";
import {marketingCopy} from "@/lib/marketing";

function MarketingNav({pathname}: {pathname: string}) {
  const menu = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    function closeAfterNavigation() { if (menu.current) menu.current.open = false; }
    closeAfterNavigation();
    window.addEventListener("hashchange", closeAfterNavigation);
    return () => window.removeEventListener("hashchange", closeAfterNavigation);
  }, [pathname]);
  const links = <>
    <Link href="/#features" onClick={close} prefetch={false}>Features</Link>
    <Link href="/examples" onClick={close} prefetch={false} aria-current={pathname === "/examples" ? "page" : undefined}>Examples</Link>
    <Link href="/pricing" onClick={close} prefetch={false} aria-current={pathname === "/pricing" ? "page" : undefined}>Pricing</Link>
    <Link href="/dashboard" onClick={close} prefetch={false}>{marketingCopy.workspaceAction}</Link>
  </>;
  function close() { if (menu.current) menu.current.open = false; }

  return <div className="commercial-nav-controls">
    <div className="marketing-nav-links">{links}</div>
    <details className="marketing-menu" ref={menu} onKeyDown={event => {
      if (event.key === "Escape" && menu.current?.open) {
        close();
        menu.current.querySelector("summary")?.focus();
      }
    }}>
      <summary aria-label="Menu"><span aria-hidden="true" /></summary>
      <div className="marketing-menu-links">{links}</div>
    </details>
    <Link className="marketing-nav-try" href={marketingCopy.startHref}
      onClick={close} prefetch={false}>{marketingCopy.startAction}</Link>
  </div>;
}

export function ApplicationNav({authEnabled = false}: {authEnabled?: boolean}) {
  const pathname = usePathname();
  const publicPage = ["/", "/examples", "/pricing", "/privacy", "/terms", "/legal"].includes(pathname);
  return <header className={publicPage ? "site-header marketing-header" : "site-header"}>
    <nav aria-label="Main navigation" className="site-nav">
      <Link className="brand" href="/">
        {/* The same compact mark is used for the browser icon. */}
        <img className="brand-mark" src="/brand/plotize-icon.svg" width="30" height="30" alt="" />
        <span>Plotize</span>
      </Link>
      {publicPage ? <MarketingNav pathname={pathname} /> : <div className="site-links">
        <Link href="/import" aria-current={pathname === "/import" ? "page" : undefined}>New project</Link>
        <Link href="/dashboard" aria-current={pathname === "/dashboard" ? "page" : undefined}>Dashboard</Link>
        <Link href="/projects" aria-current={pathname.startsWith("/projects") ? "page" : undefined}>Projects</Link>
        {authEnabled && <Link href="/account" aria-current={pathname === "/account" ? "page" : undefined}>Account</Link>}
      </div>}
    </nav>
  </header>;
}
