// managed-by: dev-squad (bootstrap-stack). Remova esta linha para assumir o arquivo.
type Check = () => Promise<void>;

const checks = new Map<string, Check>();

/** Registra uma dependência crítica para receber tráfego (ex.: a API de backend). A função lança se falhar. */
export function registerReadinessCheck(name: string, check: Check): void {
  checks.set(name, check);
}

export function clearReadinessChecks(): void {
  checks.clear();
}

/** Nomes das verificações que falharam (vazio = pronto). */
export async function failedReadinessChecks(): Promise<string[]> {
  const results = await Promise.all(
    [...checks].map(async ([name, check]) => {
      try {
        await check();
        return null;
      } catch {
        return name;
      }
    }),
  );
  return results.filter((name): name is string => name !== null);
}
