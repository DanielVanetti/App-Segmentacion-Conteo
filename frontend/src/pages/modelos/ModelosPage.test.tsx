import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ModelosPage } from "./ModelosPage";
import { renderConProveedores } from "@/test/utils";

/* Catalogo de modelos, contra MSW. La prueba no importa nada de src/mocks/. */
describe("ModelosPage", () => {
  it("lista los modelos y explica por que uno no esta disponible", async () => {
    renderConProveedores(<ModelosPage />, "/modelos");

    const yolo = (await screen.findByText("YOLO26n fold1")).closest("tr")!;
    expect(within(yolo).getByText("Predeterminado")).toBeInTheDocument();
    expect(within(yolo).getByText("Disponible")).toBeInTheDocument();

    const d2 = screen.getByText("Mask R-CNN R101 fold1").closest("tr")!;
    expect(within(d2).getByText("No disponible")).toBeInTheDocument();
    expect(within(d2).getByText(/detectron2 no esta instalado/)).toBeInTheDocument();
    // Un modelo que no se puede usar no puede ser el predeterminado.
    expect(within(d2).getByRole("button", { name: /predeterminado/i })).toBeDisabled();
  });

  it("sube el zip de Colab y el modelo aparece en la lista", async () => {
    const usuario = userEvent.setup();
    renderConProveedores(<ModelosPage />, "/modelos");
    await screen.findByText("YOLO26n fold1");

    const zip = new File(["pesos"], "final_run.zip", { type: "application/zip" });
    await usuario.type(screen.getByLabelText(/^nombre$/i), "YOLOv8n final");
    await usuario.upload(screen.getByLabelText(/archivo/i), zip);
    await usuario.click(screen.getByRole("button", { name: /subir modelo/i }));

    const fila = (await screen.findByText("YOLOv8n final")).closest("tr")!;
    expect(within(fila).getByText("YOLO")).toBeInTheDocument();
    expect(within(fila).getByText("Disponible")).toBeInTheDocument();
    // El formulario queda listo para otro.
    expect(screen.getByLabelText(/^nombre$/i)).toHaveValue("");
  });

  it("un modelo de detectree2 subido queda registrado pero no disponible", async () => {
    const usuario = userEvent.setup();
    renderConProveedores(<ModelosPage />, "/modelos");
    await screen.findByText("YOLO26n fold1");

    await usuario.click(screen.getByRole("radio", { name: "detectree2" }));
    await usuario.type(screen.getByLabelText(/^nombre$/i), "Mask R-CNN fold2");
    await usuario.upload(screen.getByLabelText(/archivo/i), new File(["x"], "d2_run.zip"));
    await usuario.click(screen.getByRole("button", { name: /subir modelo/i }));

    const fila = (await screen.findByText("Mask R-CNN fold2")).closest("tr")!;
    expect(within(fila).getByText("No disponible")).toBeInTheDocument();
  });

  it("cambia el predeterminado y retira un modelo", async () => {
    const usuario = userEvent.setup();
    renderConProveedores(<ModelosPage />, "/modelos");
    await screen.findByText("YOLO26n fold1");

    // Se sube un segundo modelo de YOLO y se lo marca como predeterminado.
    await usuario.type(screen.getByLabelText(/^nombre$/i), "Otro");
    await usuario.upload(screen.getByLabelText(/archivo/i), new File(["x"], "best.pt"));
    await usuario.click(screen.getByRole("button", { name: /subir modelo/i }));
    const otro = (await screen.findByText("Otro")).closest("tr")!;
    await usuario.click(within(otro).getByRole("button", { name: /predeterminado/i }));
    expect(await within(otro).findByText("Predeterminado")).toBeInTheDocument();

    const viejo = screen.getByText("YOLO26n fold1").closest("tr")!;
    await usuario.click(within(viejo).getByRole("button", { name: /retirar/i }));
    await usuario.click(within(viejo).getByRole("button", { name: /confirmar/i }));
    await screen.findByText("Otro");
    expect(screen.queryByText("YOLO26n fold1")).not.toBeInTheDocument();
  });

  it("edita el nombre y la descripcion de un modelo", async () => {
    const usuario = userEvent.setup();
    renderConProveedores(<ModelosPage />, "/modelos");
    await usuario.click(await screen.findByRole("button", { name: "Editar YOLO26n fold1" }));

    const dialogo = screen.getByRole("dialog");
    const nombre = within(dialogo).getByLabelText("Nombre");
    await usuario.clear(nombre);
    await usuario.type(nombre, "YOLO26n fold1 (100 epocas)");
    await usuario.type(within(dialogo).getByLabelText("Descripcion"), " Revisado.");
    await usuario.click(within(dialogo).getByRole("button", { name: "Guardar cambios" }));

    expect(await screen.findByText("YOLO26n fold1 (100 epocas)")).toBeInTheDocument();
    expect(screen.getByText(/Revisado\./)).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
