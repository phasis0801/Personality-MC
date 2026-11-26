"""Local recognition of the exclusive-equipment no-normal-options notice."""
import base64
import zlib
import cv2
import numpy as np

REGIONS = ((563,148,155,42,39,11),(373,345,535,34,134,9),(548,540,185,41,47,11))
DATA = (
    'eJyFkdtuxCAMRKUx99hcsiHJqv//n7VpN33sYCRkjgweAyBd/yp3FXWPkjRoOBBRd4RQQdswFcVCuVvBrUDFqPT2Wt69K3O/QCG3L8nBytG7AteV+0gvoVsxuLuK9BPwPHkWZ1QbM+GM1Oc4ha6FXVvOMkFV/PAimmqdwh5mQGMNOg2jamJE/fatO1qfnptshCZOsWkv8MJqcWkpWs4dWyyHB+/7XuiwlF71mlJAsUaPbC3EXW0bCWYE0cv9+CTbY1nLy9vWubVfh823JS4PJgmL89E/uc9A6G8ydvwGbI8MrA==',
    'eJydVNly3TAInQG0WtaC9pv8/3cW22mbNnlp8RhmDILDERjgp+Cl6DH4mN8e/BT0hxNv+TDfyReXfIAvkphjUpZLcEkdK5h0Fyp3aGgBGV146rrBFE3QzkUjMam1SkgJTQHUXIsqqFvrAVNln8l6deqoSkk6Su3UD7yyFg3grbzeMnvvbxS+t6OFkGYOTe9zu5eTCvpd4kBNPdWkoxCRfJy6BHa1jsiSVm1FNYBaqi5p0W57LEwZzUI1Ao0Ysm22ovbTVgDb1YobMYymIJ0A8TyzpnjeKEyttpVwjrSHmna6pQGP7qUl0JMuFK5L1wqgn90LipAjV2ku9JkJzvejXSj8u08L9avtCGZ1Gkd4zX7VP9i+OTDDrmNjjGRZfaCIore6ULS9+5u+UMQGRzttugpoUoHuG4FOKYsIc1SSzab0ebLwVfpYnX033U6hosszdX3VNXzVR+wqJHNxQdPYJjchNCKr1kX8JxTxHjNKSjUdxk6hgdDd+s3PW6vmmhrrEvrTGKOuSShlO4wKi6Cg4X11pC3SQCTjLqu5N48Qe68YZhUuzDjgYgRyGqZByM4PSCPneZ63fkZ+EypJYqKgkIM13Re1npVZuUw8Ct5zjZO5aphKDojvldPy4BhJi99VIg2xkMwFboXDkLXaViXwbxSFV9oUR8obpJzJ56PBXrkrM19tOxvB11LijeLZkcPnJLPcSilyP8BijaRjltlFiW0GTGNOguKxZnCTNlJv9U6gz186jpF9uCrwsxbuQ/M3m/vP8tdvQdF/5PgBrX4qTg==',
    'eJyd0c0OgjAQBODQdnf7R+mWlkrQ939NEROk6kH8bjuZzGUB/mXwTFuX1NxoIlkCF5DcZxvHWs0x8DWXZO0Y2LY7sI4Az7UdcckWnoaeyqEuV3ApSs+zlg1M1WeDOXnNe9g9xIXL4rqWZo6MHWBHcQ/FJt9uo3gjwzBMJJwXEl7hRtUryi8CSZtT6vdAPZFXPznzmdUdZRMMqw==',
)
REFS = tuple(np.frombuffer(zlib.decompress(base64.b64decode(s)),dtype=np.uint8).reshape(r[5],r[4])
             for s,r in zip(DATA,REGIONS))


def exclusive_sale_shortage(img):
    # Require the exact no-normal-option body, shortage header AND OK control.
    # Never treat a generic alert or a sale-capacity warning as exhaustion.
    if img is None or img.shape[:2] != (720,1280):
        return False
    for (x,y,w,h,ww,hh),ref,threshold in zip(REGIONS,REFS,(.90,.93,.90)):
        patch=cv2.cvtColor(img[y:y+h,x:x+w],cv2.COLOR_BGR2GRAY)
        desc=cv2.resize(patch,(ww,hh),interpolation=cv2.INTER_AREA)//8
        if desc.std()<1 or float(desc.mean())<float(ref.mean())*.70:
            return False
        score=float(cv2.matchTemplate(desc.astype(np.float32),ref.astype(np.float32),cv2.TM_CCOEFF_NORMED)[0,0])
        if not np.isfinite(score) or score<threshold:
            return False
    return True
