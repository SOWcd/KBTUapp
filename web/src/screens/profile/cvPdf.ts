import pdfMake from 'pdfmake/build/pdfmake.js';
import fonts from 'pdfmake/build/vfs_fonts.js';
import type { Content } from 'pdfmake/interfaces';

type Entry = { title: string; sub: string; description: string };

export async function cvPdf(name: string, headline: string, contacts: string, sections: { title: string; items: Entry[] }[]) {
  pdfMake.addVirtualFileSystem(fonts);
  const content: Content[] = [{ text: name, fontSize: 25, bold: true }];
  if (headline) content.push({ text: headline, fontSize: 13, margin: [0, 4, 0, 0] });
  if (contacts) content.push({ text: contacts, style: 'detail', margin: [0, 6, 0, 0] });
  for (const { title, items } of sections) {
    content.push({ text: title, style: 'section', headlineLevel: 1 });
    for (const item of items) {
      const stack: Content[] = [{ text: item.title, bold: true }];
      if (item.sub) stack.push({ text: item.sub, style: 'detail' });
      if (item.description) stack.push({ text: item.description, margin: [0, 3, 0, 0] });
      content.push({ stack, margin: [0, 0, 0, 7] });
    }
  }
  const blob = await pdfMake.createPdf({
    info: { title: 'CV' }, pageSize: 'A4', pageMargins: [44, 44, 44, 44], content,
    defaultStyle: { fontSize: 11, color: '#16191f', lineHeight: 1.2 },
    styles: {
      detail: { color: '#4d5563' },
      section: { fontSize: 13, bold: true, margin: [0, 14, 0, 6] },
    },
    pageBreakBefore: (node, container) => node.headlineLevel === 1 && !container.getFollowingNodesOnPage().length,
  }).getBlob();
  return new File([blob], 'CV.pdf', { type: 'application/pdf' });
}
