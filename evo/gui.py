"""
Interfaz Gráfica de Usuario (GUI) super minimalista, moderna y fluida con CustomTkinter.
"""

import sys
import os
import threading
import json
from pathlib import Path
from typing import Optional

import customtkinter as ctk
from PIL import Image

from evo import config
from evo.agent import DesktopAgent
from evo.actions.core import ACTION_REGISTRY

# Configuración global de CustomTkinter
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class MinimalistAssistantGUI(ctk.CTk):
    def __init__(self):
        super().__init__()

        # Configuración de la ventana principal
        self.title("AI Desktop Assistant — Local Agent")
        self.geometry(f"{config.WINDOW_WIDTH}x{config.WINDOW_HEIGHT}")
        self.minsize(680, 500)
        self.configure(fg_color="#0F1115")

        # Centrar la ventana en la pantalla
        self._center_window(config.WINDOW_WIDTH, config.WINDOW_HEIGHT)

        # Inicialización del Agente
        self.agent = DesktopAgent()
        self.is_processing = False

        # Construcción de la interfaz
        self._build_header()
        self._build_chat_area()
        self._build_input_bar()

        # Mensaje de bienvenida inicial
        self._show_welcome_screen()

    def _center_window(self, width: int, height: int):
        self.update_idletasks()
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        x = (screen_w - width) // 2
        y = (screen_h - height) // 2
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _build_header(self):
        """Barra superior minimalista con estado, selector de modelo y botón de ayuda."""
        header_frame = ctk.CTkFrame(self, fg_color="#14171F", height=50, corner_radius=0)
        header_frame.pack(fill="x", side="top", padx=0, pady=0)

        # Título y logotipo
        title_box = ctk.CTkFrame(header_frame, fg_color="transparent")
        title_box.pack(side="left", padx=18, pady=8)

        logo_label = ctk.CTkLabel(
            title_box,
            text="✦",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color="#3B82F6"
        )
        logo_label.pack(side="left", padx=(0, 8))

        app_label = ctk.CTkLabel(
            title_box,
            text=config.APP_TITLE,
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color="#F1F5F9"
        )
        app_label.pack(side="left")

        # Indicador de estado
        self.status_pill = ctk.CTkLabel(
            title_box,
            text="🟢 Listo",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color="#94A3B8"
        )
        self.status_pill.pack(side="left", padx=(15, 0))

        # Controles a la derecha
        controls_box = ctk.CTkFrame(header_frame, fg_color="transparent")
        controls_box.pack(side="right", padx=16, pady=8)

        # Botón de catálogo (+110 acciones)
        help_btn = ctk.CTkButton(
            controls_box,
            text="⚡ +110 Acciones",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color="#1E293B",
            hover_color="#334155",
            text_color="#60A5FA",
            height=28,
            corner_radius=14,
            command=self._show_actions_dialog
        )
        help_btn.pack(side="left", padx=6)

        # Selector de modelo
        self.model_menu = ctk.CTkOptionMenu(
            controls_box,
            values=config.AVAILABLE_MODELS,
            command=self._change_model,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            fg_color="#1E222A",
            button_color="#2A2F3A",
            button_hover_color="#3B82F6",
            text_color="#E2E8F0",
            height=28,
            width=175,
            corner_radius=6
        )
        self.model_menu.set(config.DEFAULT_MODEL)
        self.model_menu.pack(side="left", padx=6)

        # Botón limpiar chat
        clear_btn = ctk.CTkButton(
            controls_box,
            text="🗑",
            width=30,
            height=28,
            font=ctk.CTkFont(size=12),
            fg_color="#1E222A",
            hover_color="#DC2626",
            corner_radius=6,
            command=self._clear_chat
        )
        clear_btn.pack(side="left", padx=(4, 0))

    def _build_chat_area(self):
        """Área central de conversación con scroll automático."""
        self.chat_frame = ctk.CTkScrollableFrame(
            self,
            fg_color="#0F1115",
            corner_radius=0
        )
        self.chat_frame.pack(fill="both", expand=True, padx=16, pady=10)

    def _build_input_bar(self):
        """Barra de texto inferior estilo Spotlight / Raycast."""
        input_container = ctk.CTkFrame(self, fg_color="#14171F", height=65, corner_radius=0)
        input_container.pack(fill="x", side="bottom", padx=0, pady=0)

        inner_box = ctk.CTkFrame(input_container, fg_color="#1E222A", corner_radius=12)
        inner_box.pack(fill="x", expand=True, padx=16, pady=10)

        # Entrada de texto
        self.entry = ctk.CTkEntry(
            inner_box,
            placeholder_text="Escribe una orden o pregunta en lenguaje natural... (Enter para enviar)",
            font=ctk.CTkFont(family="Segoe UI", size=13),
            fg_color="transparent",
            border_width=0,
            text_color="#F8FAFC",
            placeholder_text_color="#64748B",
            height=40
        )
        self.entry.pack(side="left", fill="x", expand=True, padx=(14, 8), pady=4)
        self.entry.bind("<Return>", lambda event: self._send_message())
        self.entry.focus_set()

        # Botón Enviar
        self.send_btn = ctk.CTkButton(
            inner_box,
            text="➤",
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color="#3B82F6",
            hover_color="#2563EB",
            text_color="#FFFFFF",
            width=38,
            height=34,
            corner_radius=8,
            command=self._send_message
        )
        self.send_btn.pack(side="right", padx=(0, 6), pady=4)

    def _show_welcome_screen(self):
        """Muestra tarjetas de bienvenida y sugerencias iniciales."""
        self.welcome_frame = ctk.CTkFrame(self.chat_frame, fg_color="transparent")
        self.welcome_frame.pack(fill="both", expand=True, pady=30)

        header = ctk.CTkLabel(
            self.welcome_frame,
            text="¿Qué quieres hacer en tu ordenador?",
            font=ctk.CTkFont(family="Segoe UI", size=20, weight="bold"),
            text_color="#F1F5F9"
        )
        header.pack(pady=(0, 6))

        subtitle = ctk.CTkLabel(
            self.welcome_frame,
            text=f"Control total con lenguaje natural: gestión de archivos, sistema, audio, pantalla y más de {len(ACTION_REGISTRY)} acciones.",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color="#94A3B8"
        )
        subtitle.pack(pady=(0, 20))

        # Cuadrícula de ejemplos interactivos
        chips_frame = ctk.CTkFrame(self.welcome_frame, fg_color="transparent")
        chips_frame.pack(pady=10)

        suggestions = [
            ("📊 ¿Cuánta RAM y qué procesador tengo?", "Dime qué procesador tengo y cuánta memoria RAM libre hay."),
            ("🔍 Busca archivos PDF en Descargas", "Busca todos los archivos .pdf que tengo en Descargas."),
            ("🔊 Pon el volumen al 50%", "Ajusta el volumen del ordenador al 50%."),
            ("📸 Haz una captura de pantalla", "Haz una captura de pantalla completa y guárdala."),
            ("🌐 ¿Cuál es mi dirección IP pública?", "¿Cuál es mi IP pública y mi conexión actual?"),
            ("📁 Abre mi carpeta de Descargas", "Abre la carpeta de Descargas en el Explorador de Windows.")
        ]

        for i, (label, prompt) in enumerate(suggestions):
            row = i // 2
            col = i % 2
            btn = ctk.CTkButton(
                chips_frame,
                text=label,
                font=ctk.CTkFont(family="Segoe UI", size=12),
                fg_color="#181B22",
                hover_color="#242936",
                text_color="#CBD5E1",
                border_width=1,
                border_color="#2A2F3D",
                corner_radius=8,
                width=320,
                height=38,
                anchor="w",
                command=lambda p=prompt: self._execute_suggestion(p)
            )
            btn.grid(row=row, column=col, padx=8, pady=6)

    def _execute_suggestion(self, prompt: str):
        if self.is_processing:
            return
        self.entry.delete(0, "end")
        self.entry.insert(0, prompt)
        self._send_message()

    def _send_message(self):
        text = self.entry.get().strip()
        if not text or self.is_processing:
            return

        # Limpiar entrada y ocultar pantalla de bienvenida
        self.entry.delete(0, "end")
        if hasattr(self, "welcome_frame") and self.welcome_frame.winfo_exists():
            self.welcome_frame.destroy()

        # Mostrar mensaje del usuario
        self._add_message_bubble("user", text)

        # Estado procesando
        self.is_processing = True
        self.send_btn.configure(state="disabled")
        self._set_status("🟡 Pensando...")

        # Lanzar en hilo secundario para mantener la GUI 100% fluida
        threading.Thread(target=self._agent_thread_worker, args=(text,), daemon=True).start()

    def _agent_thread_worker(self, user_text: str):
        def status_cb(s: str):
            self.after(0, lambda msg=s: self._set_status(msg))

        def action_cb(name: str, args: dict, res: dict):
            self.after(0, lambda n=name, a=args, r=res: self._add_action_pill(n, a, r))

        reply = "Listo."
        try:
            result = self.agent.process_user_input(
                user_text,
                status_callback=status_cb,
                action_callback=action_cb
            )
            reply = result.get("reply", "Listo.")
        except Exception as e:
            reply = f"⚠️ Error inesperado al procesar la orden: {e}"
        finally:
            self.after(0, lambda r_text=reply: self._on_agent_complete(r_text))

    def _on_agent_complete(self, reply: str):
        self._add_message_bubble("assistant", reply)
        self.is_processing = False
        self.send_btn.configure(state="normal")
        self._set_status("🟢 Listo")
        self.entry.focus_set()

    def _set_status(self, text: str):
        color = "#10B981" if "Listo" in text else "#F59E0B" if "Pensando" in text else "#3B82F6"
        self.status_pill.configure(text=text, text_color=color)

    def _add_message_bubble(self, sender: str, text: str):
        """Agrega una burbuja de mensaje con diseño moderno."""
        is_user = (sender == "user")
        row_frame = ctk.CTkFrame(self.chat_frame, fg_color="transparent")
        row_frame.pack(fill="x", pady=6)

        bubble_fg = "#2563EB" if is_user else "#1A1D24"
        text_color = "#FFFFFF" if is_user else "#F1F5F9"
        border_color = "#3B82F6" if is_user else "#2A2F3D"

        bubble = ctk.CTkFrame(
            row_frame,
            fg_color=bubble_fg,
            corner_radius=12,
            border_width=1,
            border_color=border_color
        )

        # Alinear a la derecha para usuario, izquierda para asistente
        if is_user:
            bubble.pack(side="right", padx=(80, 4), anchor="e")
        else:
            bubble.pack(side="left", padx=(4, 80), anchor="w")

        msg_label = ctk.CTkLabel(
            bubble,
            text=text,
            font=ctk.CTkFont(family="Segoe UI", size=13),
            text_color=text_color,
            justify="left",
            wraplength=580
        )
        msg_label.pack(padx=14, pady=10)

        # Auto-scroll al fondo
        self._scroll_to_bottom()

    def _add_action_pill(self, name: str, args: dict, res: dict):
        """Muestra una píldora visual que indica la acción ejecutada en el sistema."""
        row_frame = ctk.CTkFrame(self.chat_frame, fg_color="transparent")
        row_frame.pack(fill="x", pady=2)

        pill = ctk.CTkFrame(
            row_frame,
            fg_color="#121820",
            border_width=1,
            border_color="#1E293B",
            corner_radius=8
        )
        pill.pack(side="left", padx=8)

        status_icon = "✓" if res.get("status") == "ok" else "✕"
        status_color = "#10B981" if res.get("status") == "ok" else "#EF4444"

        args_str = ", ".join([f"{k}={repr(v)[:25]}" for k, v in args.items()]) if args else ""
        label_text = f"⚡ {name}({args_str})  [{status_icon}]"

        lbl = ctk.CTkLabel(
            pill,
            text=label_text,
            font=ctk.CTkFont(family="Consolas", size=11),
            text_color=status_color
        )
        lbl.pack(padx=10, pady=4)

        self._scroll_to_bottom()

    def _scroll_to_bottom(self):
        self.update_idletasks()
        try:
            self.chat_frame._parent_canvas.yview_moveto(1.0)
        except Exception:
            pass

    def _change_model(self, selected_model: str):
        self.agent.set_model(selected_model)
        self._set_status(f"Modelo: {selected_model}")
        self.after(2000, lambda: self._set_status("🟢 Listo"))

    def _clear_chat(self):
        self.agent.clear_history()
        for widget in self.chat_frame.winfo_children():
            widget.destroy()
        self._show_welcome_screen()

    def _show_actions_dialog(self):
        """Muestra una ventana modal con el catálogo clasificado de las +110 acciones."""
        dialog = ctk.CTkToplevel(self)
        dialog.title(f"Catálogo de Acciones ({len(ACTION_REGISTRY)} Acciones Reales)")
        dialog.geometry("740x550")
        dialog.configure(fg_color="#0F1115")
        dialog.transient(self)
        dialog.grab_set()

        # Cabecera
        head = ctk.CTkLabel(
            dialog,
            text=f"Catálogo de Capacidades del Sistema (+{len(ACTION_REGISTRY)} Acciones)",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color="#F1F5F9"
        )
        head.pack(pady=12)

        # Scroll de acciones
        scroll = ctk.CTkScrollableFrame(dialog, fg_color="#14171F", corner_radius=10)
        scroll.pack(fill="both", expand=True, padx=16, pady=(0, 16))

        # Agrupar por categoría
        by_category = {}
        for item in ACTION_REGISTRY.values():
            cat = item["category"]
            if cat not in by_category:
                by_category[cat] = []
            by_category[cat].append(item)

        for cat, items in by_category.items():
            cat_header = ctk.CTkLabel(
                scroll,
                text=f"{cat} ({len(items)} acciones)",
                font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
                text_color="#60A5FA",
                anchor="w"
            )
            cat_header.pack(fill="x", pady=(10, 4), padx=6)

            for act in items:
                params_str = ", ".join([f"{k}: {v}" for k, v in act["parameters"].items()])
                p_text = f"({params_str})" if params_str else "()"

                box = ctk.CTkFrame(scroll, fg_color="#1A1E27", corner_radius=6)
                box.pack(fill="x", pady=2, padx=4)

                name_lbl = ctk.CTkLabel(
                    box,
                    text=f"• {act['name']}{p_text}",
                    font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
                    text_color="#E2E8F0",
                    anchor="w"
                )
                name_lbl.pack(fill="x", padx=8, pady=(4, 1))

                desc_lbl = ctk.CTkLabel(
                    box,
                    text=f"  {act['description']}",
                    font=ctk.CTkFont(family="Segoe UI", size=11),
                    text_color="#94A3B8",
                    anchor="w"
                )
                desc_lbl.pack(fill="x", padx=8, pady=(0, 4))


def run_gui():
    app = MinimalistAssistantGUI()
    app.mainloop()


if __name__ == "__main__":
    run_gui()
