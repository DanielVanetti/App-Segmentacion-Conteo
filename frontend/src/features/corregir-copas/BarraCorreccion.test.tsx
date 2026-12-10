import { act, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it } from "vitest";
import { listarCopas } from "@/shared/api/endpoints";
import type { Copa } from "@/shared/api/types";
import { useCopas } from "@/entities/copa";
import { renderConProveedores } from "@/test/utils";
import { BarraCorreccion } from "./BarraCorreccion";
import { useCorreccionStore } from "./correccionStore";
import { useCorregirCopas } from "./useCorregirCopas";

const P = "pr-001";

function Banco({ copaId }: { copaId: string }) {
  const correccion = useCorregirCopas(P);
  const copas = useCopas(P);
  const copa = copas.data?.find((c) => c.id === copaId) ?? null;
  return (
    <>
      <p>{copa?.eliminada ? "descartada" : "activa"}</p>
      <BarraCorreccion
        correccion={correccion}
        seleccionada={copa}
        onGuardarContorno={() => undefined}
        onUnir={() => undefined}
        onCancelar={() => useCorreccionStore.getState().fijarHerramienta("seleccionar")}
      />
    </>
  );
}

async function primeraCopa(): Promise<Copa> {
  return (await listarCopas(P))[0];
}

beforeEach(() => {
  useCorreccionStore.setState({
    proyectoId: P,
    herramienta: "seleccionar",
    historial: [],
    mostrarDescartadas: false,
    paraUnir: [],
    contornoPendiente: null,
  });
});

describe("BarraCorreccion", () => {
  it("descarta, deshace con el boton y vuelve a descartar con Supr", async () => {
    const usuario = userEvent.setup();
    const copa = await primeraCopa();
    renderConProveedores(<Banco copaId={copa.id} />);
    expect(await screen.findByText("activa")).toBeInTheDocument();

    await usuario.click(screen.getByRole("button", { name: /descartar/i }));
    expect(await screen.findByText("descartada")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /restaurar/i })).toBeInTheDocument();

    await usuario.click(screen.getByRole("button", { name: /deshacer/i }));
    expect(await screen.findByText("activa")).toBeInTheDocument();

    await usuario.keyboard("{Delete}");
    expect(await screen.findByText("descartada")).toBeInTheDocument();
    await usuario.keyboard("{Control>}z{/Control}");
    expect(await screen.findByText("activa")).toBeInTheDocument();
  });

  it("editar y dividir piden una copa seleccionada", async () => {
    renderConProveedores(<Banco copaId="no-existe" />);
    expect(await screen.findByRole("button", { name: /editar contorno/i })).toBeDisabled();
    expect(screen.getByRole("button", { name: /dividir/i })).toBeDisabled();
    expect(screen.getByRole("button", { name: /agregar/i })).toBeEnabled();
  });

  it("al pasar a Unir la copa seleccionada queda marcada", async () => {
    const usuario = userEvent.setup();
    const copa = await primeraCopa();
    renderConProveedores(<Banco copaId={copa.id} />);
    await screen.findByText("activa");
    await usuario.click(screen.getByRole("button", { name: /^unir$/i }));
    expect(useCorreccionStore.getState().paraUnir).toEqual([copa.id]);
    expect(screen.getByRole("button", { name: /unir 1 copas/i })).toBeDisabled();
    await usuario.keyboard("{Escape}");
    expect(useCorreccionStore.getState().herramienta).toBe("seleccionar");
  });
});

describe("useCorregirCopas", () => {
  function envoltura() {
    const cliente = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={cliente}>{children}</QueryClientProvider>
    );
  }

  it("divide una copa y la deshace", async () => {
    const copa = await primeraCopa();
    const total = (await listarCopas(P)).length;
    const { result } = renderHook(() => useCorregirCopas(P), { wrapper: envoltura() });
    const [x, y] = copa.centroide;
    let creadas: Copa[] = [];
    await act(async () => {
      const r = await result.current.dividir(copa.id, {
        type: "LineString",
        coordinates: [[x, y - 100], [x, y + 100]],
      });
      creadas = r?.creadas ?? [];
    });
    expect(creadas).toHaveLength(2);
    expect(await listarCopas(P)).toHaveLength(total + 1);
    await waitFor(() => expect(result.current.proximoDeshacer).toBe("Dividir copa"));

    await act(async () => {
      await result.current.deshacer();
    });
    const despues = await listarCopas(P);
    expect(despues).toHaveLength(total);
    expect(despues.some((c) => c.id === copa.id)).toBe(true);
  });

  it("un corte que no atraviesa deja el error y no apila nada", async () => {
    const copa = await primeraCopa();
    const { result } = renderHook(() => useCorregirCopas(P), { wrapper: envoltura() });
    const [x, y] = copa.centroide;
    await act(async () => {
      await result.current.dividir(copa.id, {
        type: "LineString",
        coordinates: [[x, y], [x + 1000, y]],
      });
    });
    await waitFor(() => expect(result.current.error?.message).toMatch(/atravesar/));
    expect(result.current.proximoDeshacer).toBeNull();
  });
});
