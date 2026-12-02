"""Read file contents from a raw DOS FAT12 floppy image without mounting it."""
import struct


def is_floppy(data):
    return len(data) >= 512 and data[510:512] == b'\x55\xaa' and data[0] in (0xEB, 0xE9)


def files(data):
    bps, spc, reserved, copies, root_entries, small_total, media, sectors_per_fat = \
        struct.unpack_from('<HBHBHHBH', data, 11)
    total = small_total or struct.unpack_from('<I', data, 32)[0]
    if (bps not in (512, 1024, 2048, 4096) or spc not in (1, 2, 4, 8, 16, 32, 64) or
            not reserved or copies not in (1, 2) or not root_entries or not sectors_per_fat or
            total * bps != len(data)):
        raise ValueError('Invalid FAT12 floppy geometry')
    fat_start = reserved * bps
    root_start = (reserved + copies * sectors_per_fat) * bps
    root_end = root_start + root_entries * 32
    data_start = (root_end + bps - 1) // bps * bps
    block_size = spc * bps
    cluster_count = (len(data) - data_start) // block_size
    fat = memoryview(data)[fat_start:fat_start + sectors_per_fat * bps]
    if not 0 < cluster_count < 4085 or len(fat) < (cluster_count + 2) * 3 // 2:
        raise ValueError('FAT12 cluster count exceeds the allocation table')
    if fat[:3].tobytes() != bytes((media, 255, 255)):
        raise ValueError('Invalid FAT12 allocation table')

    reserved_clusters = set()

    def read_chain(first, size=None):
        chain = bytearray()
        cluster = first
        while True:
            if not 2 <= cluster < cluster_count + 2 or cluster in reserved_clusters:
                raise ValueError('Invalid or repeated cluster in FAT12 file')
            reserved_clusters.add(cluster)
            start = data_start + (cluster - 2) * block_size
            chain.extend(data[start:start + block_size])
            offset = cluster + cluster // 2
            word = struct.unpack_from('<H', fat, offset)[0]
            cluster = word >> 4 if cluster & 1 else word & 0xFFF
            if cluster >= 0xFF8:
                break
            if size is not None and len(chain) >= size:
                raise ValueError('FAT12 allocation chain exceeds the file length')
        if size is None:
            return chain
        if len(chain) < size:
            raise ValueError('Truncated FAT12 file')
        return bytes(chain[:size])

    directories = [memoryview(data)[root_start:root_end]]
    while directories:
        directory = directories.pop()
        for offset in range(0, len(directory), 32):
            entry = directory[offset:offset + 32]
            if entry[0] == 0:
                break
            if entry[0] in (0xE5, ord('.')) or entry[11] & 0x08:
                continue
            cluster, size = struct.unpack_from('<HI', entry, 26)
            if entry[11] & 0x10:
                directories.append(read_chain(cluster))
            else:
                yield read_chain(cluster, size) if size else b''
