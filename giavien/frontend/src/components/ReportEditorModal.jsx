import { useEffect, useState } from "react";
import { Button, Modal, Space, Tooltip, message } from "antd";
import {
  AlignCenterOutlined,
  AlignLeftOutlined,
  BoldOutlined,
  ItalicOutlined,
  OrderedListOutlined,
  RedoOutlined,
  TableOutlined,
  UnderlineOutlined,
  UndoOutlined,
  UnorderedListOutlined,
} from "@ant-design/icons";
import { EditorContent, useEditor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import { TableKit } from "@tiptap/extension-table";
import TextAlign from "@tiptap/extension-text-align";
import { marked } from "marked";

function Tool({ title, active = false, disabled = false, onClick, children }) {
  return (
    <Tooltip title={title}>
      <Button
        type={active ? "primary" : "default"}
        size="small"
        disabled={disabled}
        onClick={onClick}
        aria-label={title}
      >
        {children}
      </Button>
    </Tooltip>
  );
}

/** Soạn thảo trực tiếp trên trang, rồi lưu HTML tương thích với bản xem và DOCX. */
export default function ReportEditorModal({ open, report, onClose, onSave }) {
  const [saving, setSaving] = useState(false);
  const [, setRevision] = useState(0);
  const editor = useEditor({
    extensions: [
      StarterKit,
      TableKit,
      TextAlign.configure({
        types: ["heading", "paragraph", "tableCell", "tableHeader"],
      }),
    ],
    content: "",
    onUpdate: () => setRevision((value) => value + 1),
    onSelectionUpdate: () => setRevision((value) => value + 1),
  });

  useEffect(() => {
    if (open && editor && report) {
      editor.commands.setContent(marked.parse(report.content || ""), {
        emitUpdate: false,
      });
    }
  }, [open, editor, report?.id]);

  const save = async () => {
    if (!editor) return;
    setSaving(true);
    try {
      await onSave(editor.getHTML());
      message.success("Đã lưu thay đổi báo cáo.");
      onClose();
    } catch (error) {
      message.error(
        error.response?.data?.detail || "Không lưu được thay đổi báo cáo.",
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      title="Chỉnh sửa báo cáo"
      open={open}
      onCancel={onClose}
      width={980}
      onOk={save}
      okText="Lưu thay đổi"
      okButtonProps={{ loading: saving, disabled: !editor }}
    >
      <div
        className="report-editor-toolbar"
        role="toolbar"
        aria-label="Định dạng báo cáo"
      >
        <Space size={6} wrap>
          <Tool
            title="Hoàn tác"
            disabled={!editor?.can().undo()}
            onClick={() => editor?.chain().focus().undo().run()}
          >
            <UndoOutlined />
          </Tool>
          <Tool
            title="Làm lại"
            disabled={!editor?.can().redo()}
            onClick={() => editor?.chain().focus().redo().run()}
          >
            <RedoOutlined />
          </Tool>
          <span className="report-editor-toolbar__divider" />
          <Tool
            title="Tiêu đề mục"
            active={editor?.isActive("heading", { level: 2 })}
            onClick={() =>
              editor?.chain().focus().toggleHeading({ level: 2 }).run()
            }
          >
            H2
          </Tool>
          <Tool
            title="Tiêu đề phụ"
            active={editor?.isActive("heading", { level: 3 })}
            onClick={() =>
              editor?.chain().focus().toggleHeading({ level: 3 }).run()
            }
          >
            H3
          </Tool>
          <Tool
            title="Đậm"
            active={editor?.isActive("bold")}
            onClick={() => editor?.chain().focus().toggleBold().run()}
          >
            <BoldOutlined />
          </Tool>
          <Tool
            title="Nghiêng"
            active={editor?.isActive("italic")}
            onClick={() => editor?.chain().focus().toggleItalic().run()}
          >
            <ItalicOutlined />
          </Tool>
          <Tool
            title="Gạch chân"
            active={editor?.isActive("underline")}
            onClick={() => editor?.chain().focus().toggleUnderline().run()}
          >
            <UnderlineOutlined />
          </Tool>
          <span className="report-editor-toolbar__divider" />
          <Tool
            title="Danh sách ký hiệu"
            active={editor?.isActive("bulletList")}
            onClick={() => editor?.chain().focus().toggleBulletList().run()}
          >
            <UnorderedListOutlined />
          </Tool>
          <Tool
            title="Danh sách số"
            active={editor?.isActive("orderedList")}
            onClick={() => editor?.chain().focus().toggleOrderedList().run()}
          >
            <OrderedListOutlined />
          </Tool>
          <Tool
            title="Căn trái"
            active={editor?.isActive({ textAlign: "left" })}
            onClick={() => editor?.chain().focus().setTextAlign("left").run()}
          >
            <AlignLeftOutlined />
          </Tool>
          <Tool
            title="Căn giữa"
            active={editor?.isActive({ textAlign: "center" })}
            onClick={() => editor?.chain().focus().setTextAlign("center").run()}
          >
            <AlignCenterOutlined />
          </Tool>
          <Tool
            title="Chèn bảng"
            onClick={() =>
              editor
                ?.chain()
                .focus()
                .insertTable({ rows: 3, cols: 3, withHeaderRow: true })
                .run()
            }
          >
            <TableOutlined />
          </Tool>
        </Space>
      </div>
      <div
        className="report-editor-page report-content"
        aria-label="Nội dung báo cáo"
      >
        <EditorContent editor={editor} />
      </div>
    </Modal>
  );
}
