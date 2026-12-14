import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ProyectosPage } from "./ProyectosPage";
import { renderConProveedores } from "@/test/utils";

// Escriben en varios campos: con todas las pruebas en paralelo pasan de 5 s.
describe("Editar y borrar proyectos", () => {
  it("edita el nombre y el sitio desde la tarjeta", async () => {
    const usuario = userEvent.setup();
    renderConProveedores(<ProyectosPage />);
    await usuario.click(await screen.findByRole("button", { name: "Editar Lote Norte" }));

    const nombre = screen.getByLabelText("Nombre");
    expect(nombre).toHaveValue("Lote Norte");
    await usuario.clear(nombre);
    await usuario.type(nombre, "Lote Norte bis");
    await usuario.clear(screen.getByLabelText("Sitio"));
    await usuario.type(screen.getByLabelText("Sitio"), "Hojancha");
    await usuario.click(screen.getByRole("button", { name: "Guardar cambios" }));

    expect(await screen.findByText("Lote Norte bis")).toBeInTheDocument();
    expect(screen.getByText("Hojancha")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  }, 15_000);

  it("no deja guardar sin nombre", async () => {
    const usuario = userEvent.setup();
    renderConProveedores(<ProyectosPage />);
    await usuario.click(await screen.findByRole("button", { name: "Editar Lote Norte" }));
    await usuario.clear(screen.getByLabelText("Nombre"));
    expect(screen.getByRole("button", { name: "Guardar cambios" })).toBeDisabled();
  });

  it("borrar pide escribir el nombre y quita el proyecto de la lista", async () => {
    const usuario = userEvent.setup();
    renderConProveedores(<ProyectosPage />);
    await usuario.click(await screen.findByRole("button", { name: "Borrar Quebrada Seca" }));

    const borrar = screen.getByRole("button", { name: "Borrar proyecto" });
    expect(borrar).toBeDisabled();
    await usuario.type(screen.getByLabelText(/escriba el nombre/i), "Quebrada");
    expect(borrar).toBeDisabled();
    await usuario.type(screen.getByLabelText(/escriba el nombre/i), " Seca");
    await usuario.click(borrar);

    await waitFor(() => expect(screen.queryByText("Quebrada Seca")).not.toBeInTheDocument());
    expect(screen.getByText("Lote Norte")).toBeInTheDocument();
  }, 15_000);
});
