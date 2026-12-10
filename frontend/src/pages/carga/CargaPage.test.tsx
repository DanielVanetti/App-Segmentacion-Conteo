import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { CargaPage } from "./CargaPage";
import { renderConProveedores } from "@/test/utils";

/* Carga del ortomosaico (RF-02), contra MSW. pr-004 es el proyecto sin imagen. */
function montar(proyectoId: string) {
  return renderConProveedores(
    <Routes>
      <Route path="/proyectos/:proyectoId/carga" element={<CargaPage />} />
    </Routes>,
    `/proyectos/${proyectoId}/carga`,
  );
}

describe("CargaPage", () => {
  it("sin imagen ofrece subirla en lugar de mostrar un error", async () => {
    montar("pr-004");
    expect(
      await screen.findByText("Este proyecto todavia no tiene imagen"),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /subir imagen/i })).toBeDisabled();
    expect(screen.queryByText("Validacion del archivo")).not.toBeInTheDocument();
  });

  it("sube el GeoTIFF y muestra su validacion", async () => {
    const usuario = userEvent.setup();
    montar("pr-004");
    await screen.findByText("Este proyecto todavia no tiene imagen");

    const tif = new File(["imagen"], "parcela_27.tif", { type: "image/tiff" });
    await usuario.upload(screen.getByLabelText(/archivo geotiff/i), tif);
    await usuario.click(screen.getByRole("button", { name: /subir imagen/i }));

    expect(await screen.findByText("Validacion del archivo")).toBeInTheDocument();
    // Con imagen, la tarjeta pasa a ofrecer el reemplazo.
    expect(screen.getByText("Reemplazar la imagen")).toBeInTheDocument();
    expect(screen.queryByText("Este proyecto todavia no tiene imagen")).not.toBeInTheDocument();
  });

  it("si el servidor rechaza la subida muestra su motivo", async () => {
    const usuario = userEvent.setup();
    montar("pr-inexistente");
    await screen.findByText("Este proyecto todavia no tiene imagen");

    const tif = new File(["imagen"], "parcela.tif", { type: "image/tiff" });
    await usuario.upload(screen.getByLabelText(/archivo geotiff/i), tif);
    await usuario.click(screen.getByRole("button", { name: /subir imagen/i }));

    expect(await screen.findByText("El proyecto solicitado no existe.")).toBeInTheDocument();
    expect(screen.queryByText("Validacion del archivo")).not.toBeInTheDocument();
  });

  it("con imagen ofrece reemplazarla y avisa lo que implica", async () => {
    montar("pr-001");
    expect(await screen.findByText("Reemplazar la imagen")).toBeInTheDocument();
    expect(screen.getByText(/dejan de mostrarse en el visor/)).toBeInTheDocument();
  });
});
