import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ConfiguracionInferencia } from "./ConfiguracionInferencia";
import { PARAMETROS_POR_DEFECTO } from "@/shared/api/types";
import { renderConProveedores } from "@/test/utils";

describe("ConfiguracionInferencia: eleccion del modelo", () => {
  it("preselecciona el predeterminado y lo envia con los parametros", async () => {
    const usuario = userEvent.setup();
    const onEjecutar = vi.fn();
    renderConProveedores(
      <ConfiguracionInferencia onEjecutar={onEjecutar} ejecutando={false} error={null} />,
    );

    const selector = await screen.findByLabelText("Modelo");
    expect(selector).toHaveValue("mo-001");
    await usuario.click(screen.getByRole("button", { name: /ejecutar deteccion/i }));
    expect(onEjecutar).toHaveBeenCalledWith(PARAMETROS_POR_DEFECTO, "mo-001");
  });

  it("no deja elegir un modelo no disponible", async () => {
    renderConProveedores(
      <ConfiguracionInferencia onEjecutar={vi.fn()} ejecutando={false} error={null} />,
    );
    await screen.findByLabelText("Modelo");
    const opcion = screen.getByRole("option", { name: /Mask R-CNN R101 fold1/ });
    expect(opcion).toBeDisabled();
    expect(screen.getByText(/no se pueden usar en este servidor/)).toBeInTheDocument();
  });
});
