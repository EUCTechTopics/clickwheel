"""scripts/usb_product.py: the iPod's own USB entry, also behind Apple hubs and USB-C adapters."""
import unittest

from helpers import ROOT  # noqa: F401  (puts scripts/ on sys.path)
import usb_product


def dev(product, children=(), cls=0, kind='IOUSBHostDevice', bsd=None, vendor=1452):
    n = {'IOObjectClass': kind, 'idVendor': vendor, 'idProduct': product, 'IORegistryEntryChildren': list(children)}
    if kind == 'IOUSBHostDevice':
        n['bDeviceClass'] = cls
    if bsd:
        n['BSD Name'] = bsd
    return n


def holds_for(disk):
    def holds(node):
        return node.get('BSD Name') == disk or any(holds(c) for c in node.get('IORegistryEntryChildren', []))
    return holds


class USBProduct(unittest.TestCase):
    def tree(self, product):
        ipod = dev(product, [dev(product, [dev(product, bsd='disk6')], kind='IOUSBHostInterface')])
        adapter = dev(5216, cls=17)
        return [dev(4111, [adapter, ipod], cls=9), dev(4110, cls=9)]     # Apple hubs (class 9)

    def test_behind_an_apple_hub(self):
        for product in (4617, 4618):
            found = usb_product.device_for(self.tree(product), holds_for('disk6'))
            self.assertEqual(found['idProduct'], product)

    def test_connected_directly(self):
        roots = [dev(4618, [dev(4618, bsd='disk3', kind='IOUSBHostInterface')])]
        self.assertEqual(usb_product.device_for(roots, holds_for('disk3'))['idProduct'], 4618)

    def test_other_disk_or_vendor(self):
        self.assertIsNone(usb_product.device_for(self.tree(4617), holds_for('disk9')))
        roots = [dev(1234, [dev(1, bsd='disk6', kind='IOUSBHostInterface')], vendor=0x1234)]
        self.assertIsNone(usb_product.device_for(roots, holds_for('disk6')))


if __name__ == '__main__':
    unittest.main()
