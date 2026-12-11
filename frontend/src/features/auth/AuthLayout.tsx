import type { ReactNode } from 'react'

export function AuthLayout({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-8 px-4 py-10">
      <p className="text-lg font-bold tracking-tight">NEEM STUDIO</p>
      <section className="flex w-full max-w-md flex-col gap-5 rounded-3xl border border-line bg-panel p-6 sm:p-8">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {children}
      </section>
    </main>
  )
}
